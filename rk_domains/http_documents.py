"""HTTP adapter for documents; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
from rk_core.helpers import open_containing_folder
from rk_core.helpers import open_in_default_app
from rk_core.helpers import safe_filename
from rk_core.helpers import sha256_bytes
from urllib.parse import parse_qs
from urllib.parse import urlparse
import os
import shutil
import sqlite3
import subprocess
import sys
from rk_core.file_transactions import document_transaction

class DocumentsHTTPMixin:
    rk_required_services = ('BASE_DIR', 'DESKTOP_MODE', 'DOC_STATUSES', 'DOC_TYPES', 'DRAFTS_DIR', 'FILES_DIR', 'LOCAL_MODE', 'OCR_SETUP_SCRIPT', 'PLEADING_DOC_TYPES', '_change_value', 'atomic_write_bytes', 'audit', 'case_read_only', 'db', 'describe_changes', 'doc_workspace_panel', 'document_state', 'enqueue_document_index', 'extract_document_text', 'extract_explicit_deadline_suggestions', 'immutable_audit', 'layout', 'linked_records_panel', 'log_app_exception', 'move_to_trash', 'primary_signature_text', 'render_preview', 'row_get', 'save_document_file_version', 'serve_local_file', 'serve_pdf_page', 'serve_tiff_as_png')

    def document_event_add(self, cid, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        title=(f.get('title') or '').strip()
        try: document_id=int(f.get('document_id') or 0)
        except ValueError: document_id=0
        if not title or not document_id: return self.redirect(self._case_tab_url(cid,'history'))
        author=self.current_author(f)
        with db() as con:
            if not con.execute('SELECT 1 FROM documents WHERE id=? AND case_id=?',(document_id,cid)).fetchone():
                return self.send_error(400,'Dokument nie należy do tej sprawy.')
            cur=con.execute("""INSERT INTO document_events(document_id,case_id,event_date,event_type,title,description,created_by)
                               VALUES(?,?,?,?,?,?,?)""",(document_id,cid,(f.get('event_date') or '').strip(),
                               (f.get('event_type') or 'Dotyczy').strip(),title,(f.get('description') or '').strip(),author))
            audit(con,cid,'document_event',cur.lastrowid,'Dodano zdarzenie wynikające z dokumentu',title,author)
        self.redirect(self._case_tab_url(cid,'history'))


    def document_event_delete(self, event_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        author=self.current_author(f)
        with db() as con:
            row=con.execute('SELECT * FROM document_events WHERE id=?',(event_id,)).fetchone()
            if not row: return self.send_error(404)
            con.execute('UPDATE document_events SET is_archived=1 WHERE id=?',(event_id,))
            audit(con,row['case_id'],'document_event',event_id,'Zarchiwizowano zdarzenie dokumentu',row['title'],author)
            cid=row['case_id']
        self.redirect(self._case_tab_url(cid,'history'))


    def document_deadline_suggest(self, did, f):
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        extract_explicit_deadline_suggestions = self.rk_runtime.extract_explicit_deadline_suggestions
        layout = self.rk_runtime.layout
        row_get = self.rk_runtime.row_get
        with db() as con:
            d = con.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
            if not d:
                return self.send_error(404)
            cid = d['case_id']
            text = str(row_get(d, 'extracted_text', '') or '')
        target = f.get('return_to') or f'/case/{cid}#deadlines'
        if not text:
            enqueue_document_index(did)
            return self.send_html(layout('Analiza terminu', f"<div class='card'><h1>Dokument jest indeksowany</h1><p>Najpierw program musi odczytać tekst dokumentu. Nie utworzono żadnego terminu automatycznie.</p><a class='btn primary' href='{esc(target)}'>Wróć do sprawy</a></div>", 'cases'))
        with db() as con:
            found = extract_explicit_deadline_suggestions(con, did)
        if not found:
            return self.send_html(layout('Analiza terminu', f"<div class='card'><h1>Nie wykryto jawnego terminu</h1><p>Program nie znalazł w odczytanej treści sformułowania typu „w terminie X dni”. Nie utworzono terminu i nie zastosowano żadnego domyślnego okresu.</p><a class='btn primary' href='{esc(target)}'>Wróć</a></div>", 'cases'))
        self.redirect(target)


    def document_edit(self,did):
        DOC_STATUSES = self.rk_runtime.DOC_STATUSES
        DOC_TYPES = self.rk_runtime.DOC_TYPES
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        row_get = self.rk_runtime.row_get
        with db() as con:
            d=con.execute("SELECT d.*,c.signature,c.title case_title FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,)).fetchone()
            if d and case_read_only(con,d['case_id']):
                return self.send_html(layout('Sprawa tylko do odczytu',f"<div class='readonly-banner'>Sprawa jest zakończona i zablokowana. <a class='btn' href='/case/{d['case_id']}'>Wróć</a></div>",'documents'),403)
            tasks=con.execute("SELECT id,title,due_date,status FROM tasks WHERE case_id=? ORDER BY status,CASE WHEN due_date='' THEN 1 ELSE 0 END,due_date,id",(d['case_id'],)).fetchall() if d else []
            versions=con.execute("SELECT * FROM document_versions WHERE document_id=? ORDER BY version_no DESC",(did,)).fetchall() if d else []
            children=con.execute("SELECT id,title,original_name FROM documents WHERE parent_document_id=? ORDER BY attachment_order,id",(did,)).fetchall() if d else []
        if not d: return self.send_error(404)
        opts=''.join(f"<option value='{esc(x)}' {'selected' if d['doc_type']==x else ''}>{esc(x)}</option>" for x in DOC_TYPES)
        status_opts=''.join(f"<option value='{esc(x)}' {'selected' if d['doc_status']==x else ''}>{esc(x)}</option>" for x in DOC_STATUSES)
        task_opts=['<option value="">— bez powiązanego zadania / terminu —</option>']
        for t in tasks:
            label=t['title']+((' · '+fmt_date(t['due_date'])) if t['due_date'] else '')
            task_opts.append(f"<option value='{t['id']}' {'selected' if row_get(d,'linked_task_id',None)==t['id'] else ''}>{esc(label)}</option>")
        current=f"Aktualny plik: <b>{esc(d['original_name'])}</b>" if d['stored_name'] else "Brak podpiętego pliku."
        idx=f"Zindeksowano: {esc(d['indexed_at'])}" if d['indexed_at'] else 'Treść nie była jeszcze indeksowana.'
        version_rows=''.join(f"<tr><td>v{x['version_no']}</td><td>{esc(str(x['created_at'])[:16])}</td><td>{esc(x['original_name'])}</td><td>{esc(x['created_by'])}</td><td><form method='post' action='/document/{did}/version/{x['id']}/restore' onsubmit=\"return confirm('Przywrócić tę wersję pliku? Bieżący plik zostanie wcześniej zachowany jako kolejna wersja.');\"><button class='btn small'>Przywróć</button></form></td></tr>" for x in versions)
        versions_card=f"<div class='card'><h2>Historia wersji pliku</h2><p class='small muted'>Poprzedni plik jest automatycznie zachowywany przed każdą podmianą.</p><table><tr><th>Wersja</th><th>Data</th><th>Plik</th><th>Autor</th><th></th></tr>{version_rows or '<tr><td colspan=5>Brak starszych wersji.</td></tr>'}</table></div>"
        attachment_rows=''.join(f"<div class='document-attachment-item'><span>📎 <a href='/document/{x['id']}/open'><b>{esc(x['title'])}</b></a><small class='muted'> · {esc(x['original_name'] or 'bez pliku')}</small></span><span><a class='btn small' href='/document/{x['id']}/edit'>Edytuj</a> <form class='inline' method='post' action='/document/{x['id']}/delete' onsubmit=\"return confirm('Przenieść ten załącznik do Kosza?');\"><input type='hidden' name='case_id' value='{d['case_id']}'><input type='hidden' name='return_to' value='/document/{did}/edit'><button class='btn small danger'>Do kosza</button></form></span></div>" for x in children)
        attachments_field='' if row_get(d,'parent_document_id',None) else f'''<div class="full"><label>Dodaj kolejne załączniki</label><input type="file" name="attachments[]" multiple><div class="small muted">Możesz wskazać kilka plików naraz. Zostaną dopisane pod tym dokumentem bez usuwania obecnych załączników.</div></div>'''
        attachment_content=attachment_rows or "<div class='empty'>Brak załączników. Dodaj je w formularzu powyżej.</div>"
        attachments_card='' if row_get(d,'parent_document_id',None) else f"<br><div class='card'><h2>Załączniki ({len(children)})</h2><div class='document-attachment-list'>{attachment_content}</div></div>"
        body=f'''<div class="topbar"><div><h1>Edytuj dokument</h1><div class="sub">{esc(d['signature'] or d['case_title'])}</div></div></div><div class="card"><form method="post" enctype="multipart/form-data" action="/document/{did}/update" class="form-grid"><input type="hidden" name="case_id" value="{d['case_id']}"><input type="hidden" name="return_to" value="/case/{d['case_id']}?tab=documents"><div><label>Data dokumentu</label><input type="date" name="doc_date" value="{esc(d['doc_date'])}"></div><div><label>Data wpływu</label><input type="date" name="received_date" value="{esc(d['received_date'])}"></div><div><label>Data doręczenia</label><input type="date" name="delivered_date" value="{esc(row_get(d,'delivered_date',''))}"></div><div><label>Rodzaj</label><select name="doc_type">{opts}</select></div><div><label>Status dokumentu</label><select name="doc_status">{status_opts}</select></div><div><label>Nadawca</label><input name="sender" value="{esc(row_get(d,'sender',''))}"></div><div><label>Autor dokumentu</label><input name="document_author" value="{esc(row_get(d,'document_author',''))}"></div><div><label>Tagi</label><input name="tags" value="{esc(row_get(d,'tags',''))}" placeholder="np. dowód, odpowiedź, pilne"></div><div class="full"><label>Powiązane zadanie / termin</label><select name="linked_task_id">{''.join(task_opts)}</select></div><div class="full"><label>Tytuł</label><input name="title" required value="{esc(d['title'])}"></div><div class="full"><label>Opis</label><textarea name="description">{esc(d['description'])}</textarea></div><div class="full"><label>Podmień / dodaj plik główny</label><input type="file" name="file"><div class="small muted">{current} Wybranie nowego pliku automatycznie zachowa poprzednią wersję. {idx}</div><label style="font-weight:500"><input style="width:auto" type="checkbox" name="allow_duplicate" value="1"> Zezwól na identyczny plik, jeśli świadomie chcę duplikat</label></div>{attachments_field}<div class="full"><button class="btn primary">Zapisz zmiany</button> <a class="btn" href="/case/{d['case_id']}?tab=documents">Anuluj</a></div></form></div>{attachments_card}<br>{versions_card}'''
        self.send_html(layout("Edycja dokumentu",body,"documents"))


    def document_update(self,did,f,files):
        FILES_DIR = self.rk_runtime.FILES_DIR
        PLEADING_DOC_TYPES = self.rk_runtime.PLEADING_DOC_TYPES
        _change_value = self.rk_runtime._change_value
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        row_get = self.rk_runtime.row_get
        save_document_file_version = self.rk_runtime.save_document_file_version
        a=self.current_author(f)
        title=(f.get('title','') or '').strip()
        if not title:
            return self.send_html(layout('Brak tytułu',f"<div class='error'>Tytuł dokumentu jest wymagany.</div><a class='btn' href='/document/{did}/edit'>Wróć</a>",'documents'),400)
        main_upload=files.get('file') if isinstance(files,dict) else None
        if isinstance(main_upload,list): main_upload=main_upload[0] if main_upload else None
        attachment_files=files.get('attachments[]',[]) if isinstance(files,dict) else []
        if isinstance(attachment_files,tuple): attachment_files=[attachment_files]
        attachment_files=[x for x in attachment_files if x and x[0]]
        indexed_ids=[]
        with document_transaction(db, FILES_DIR) as (con, tx):
            d=con.execute("SELECT * FROM documents WHERE id=?",(did,)).fetchone()
            if not d: return self.send_error(404)
            if case_read_only(con,d['case_id']): return self.send_error(403,'Sprawa zakończona jest tylko do odczytu.')
            if row_get(d,'parent_document_id',None): attachment_files=[]
            cid=d['case_id']; stored=d['stored_name']; original=d['original_name']; newdata=None; oldstored=''
            if main_upload and main_upload[0]:
                original=safe_filename(main_upload[0]); newdata=main_upload[1]

            # Wszystkie konflikty sprawdzamy przed zapisaniem pierwszego pliku,
            # aby częściowo wykonana edycja nie zostawiła osieroconych załączników.
            upload_hashes=[]
            if newdata is not None: upload_hashes.append(('plik główny',sha256_bytes(newdata),did))
            upload_hashes.extend((safe_filename(x[0]),sha256_bytes(x[1]),None) for x in attachment_files)
            if not f.get('allow_duplicate'):
                seen=set()
                for label_text,file_hash,excluded_id in upload_hashes:
                    if file_hash in seen:
                        body=f"<div class='conflict-box'><h1>Powtórzony plik</h1><p>Plik <b>{esc(label_text)}</b> został wybrany więcej niż raz.</p><a class='btn' href='/document/{did}/edit'>Wróć</a></div>"
                        return self.send_html(layout('Wykryto duplikat',body,'documents'),409)
                    seen.add(file_hash)
                    sql="SELECT d.id,d.title,d.case_id,c.signature,c.internal_signature FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.file_hash=?"
                    params=[file_hash]
                    if excluded_id: sql+=' AND d.id<>?'; params.append(excluded_id)
                    dup=con.execute(sql+' LIMIT 1',params).fetchone()
                    if dup:
                        case_label=primary_signature_text(dup['case_id'],dup['signature'],dup['internal_signature'])
                        body=f"<div class='conflict-box'><h1>Identyczny dokument już istnieje</h1><p>Plik <b>{esc(label_text)}</b> jest już zapisany jako <b>{esc(dup['title'])}</b> w sprawie <a href='/case/{dup['case_id']}'>{esc(case_label)}</a>.</p><p>Jeśli to celowe, wróć i zaznacz „Zezwól na identyczny plik”.</p><a class='btn' href='/document/{did}/edit'>Wróć</a></div>"
                        return self.send_html(layout('Wykryto duplikat',body,'documents'),409)

            folder=FILES_DIR/f"sprawa_{cid}"; folder.mkdir(parents=True,exist_ok=True)
            if newdata is not None:
                oldstored=stored
                newstored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"
                tx.write(folder/newstored,newdata); stored=newstored
            try: linked=int(f.get('linked_task_id') or 0) or None
            except Exception: linked=None
            if linked and not con.execute('SELECT 1 FROM tasks WHERE id=? AND case_id=?',(linked,cid)).fetchone(): linked=None
            new_values={
                'doc_date':f.get('doc_date',''),'received_date':f.get('received_date',''),'delivered_date':f.get('delivered_date',''),
                'doc_type':f.get('doc_type','Inne'),'doc_status':f.get('doc_status','Aktywny'),'title':title,
                'description':f.get('description','').strip(),'sender':f.get('sender','').strip(),
                'document_author':f.get('document_author','').strip(),'tags':f.get('tags','').strip(),'linked_task_id':linked
            }
            details=describe_changes(d,new_values,{
                'doc_date':'Data dokumentu','received_date':'Data wpływu','delivered_date':'Data doręczenia','doc_type':'Rodzaj',
                'doc_status':'Status dokumentu','title':'Tytuł','description':'Opis','sender':'Nadawca','document_author':'Autor dokumentu','tags':'Tagi'
            },compact_fields={'description'})
            if row_get(d,'linked_task_id',None) != linked:
                old_t=con.execute('SELECT title FROM tasks WHERE id=?',(row_get(d,'linked_task_id',None),)).fetchone() if row_get(d,'linked_task_id',None) else None
                new_t=con.execute('SELECT title FROM tasks WHERE id=?',(linked,)).fetchone() if linked else None
                details=(details+'\n'+f"• Powiązane zadanie / termin: {_change_value(old_t['title'] if old_t else '—')} → {_change_value(new_t['title'] if new_t else '—')}").strip()
            if newdata is not None:
                details=(details+'\n'+f"• Plik: {_change_value(d['original_name'])} → {_change_value(original)}").strip()
                save_document_file_version(con,did,a,tx=tx)
            con.execute("UPDATE documents SET doc_date=?,received_date=?,delivered_date=?,doc_type=?,doc_status=?,title=?,description=?,sender=?,document_author=?,tags=?,linked_task_id=?,stored_name=?,original_name=?,updated_by=? WHERE id=?",
                        (new_values['doc_date'],new_values['received_date'],new_values['delivered_date'],new_values['doc_type'],new_values['doc_status'],title,new_values['description'],new_values['sender'],new_values['document_author'],new_values['tags'],linked,stored,original,a,did))
            if newdata is not None:
                con.execute("UPDATE documents SET file_hash=?,extracted_text='',indexed_at='',ocr_status='kolejka' WHERE id=?",(sha256_bytes(newdata),did))
                indexed_ids.append(did)
                if oldstored:
                    tx.retire(folder/oldstored)
            else:
                try:
                    cur=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone(); con.execute('DELETE FROM document_fts WHERE document_id=?',(did,)); con.execute('INSERT INTO document_fts(document_id,case_id,title,filename,body) VALUES(?,?,?,?,?)',(did,cid,cur['title'],cur['original_name'],cur['extracted_text']))
                except sqlite3.DatabaseError: pass

            next_order=int(con.execute('SELECT COALESCE(MAX(attachment_order),0)+1 FROM documents WHERE parent_document_id=?',(did,)).fetchone()[0])
            for offset,item in enumerate(attachment_files):
                aname=safe_filename(item[0]); adata=item[1]
                astored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{aname}"
                tx.write(folder/astored,adata)
                atitle=Path(aname).stem or f"Załącznik {next_order+offset}"
                acur=con.execute('''INSERT INTO documents(case_id,doc_date,received_date,delivered_date,doc_type,doc_status,title,description,
                    sender,document_author,tags,linked_task_id,stored_name,original_name,parent_document_id,attachment_order,
                    created_by,updated_by,file_hash,ocr_status) VALUES(?,?,?,?,?,'Aktywny',?,'',?,?,?,?,?,?,?,?,?,?,?,'kolejka')''',
                    (cid,new_values['doc_date'],new_values['received_date'],new_values['delivered_date'],'Załącznik',atitle,
                     new_values['sender'],new_values['document_author'],'załącznik',linked,astored,aname,did,next_order+offset,a,a,sha256_bytes(adata)))
                indexed_ids.append(acur.lastrowid)
                audit(con,cid,'document',acur.lastrowid,'Dodano załącznik do dokumentu',f"Dokument: {_change_value(title)}\nPlik: {_change_value(aname)}",a)
            if attachment_files:
                details=(details+'\n'+f"• Dodano załączniki: {len(attachment_files)}").strip()
            if details:
                action='Edytowano pismo' if new_values['doc_type'] in PLEADING_DOC_TYPES else 'Edytowano dokument'
                audit(con,cid,'document',did,action,details,a)
        for indexed_id in indexed_ids: enqueue_document_index(indexed_id)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f"/case/{cid}")


    def document_version_restore(self,did,vid,f):
        FILES_DIR = self.rk_runtime.FILES_DIR
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        save_document_file_version = self.rk_runtime.save_document_file_version
        author=self.current_author(f)
        with document_transaction(db, FILES_DIR) as (con, tx):
            d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone()
            v=con.execute('SELECT * FROM document_versions WHERE id=? AND document_id=?',(vid,did)).fetchone()
            if not d or not v: return self.send_error(404)
            src=FILES_DIR/f"sprawa_{d['case_id']}"/v['stored_name']
            if not src.is_file(): return self.send_error(404,'Nie znaleziono pliku tej wersji.')
            save_document_file_version(con,did,author,tx=tx)
            restored_name=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{safe_filename(v['original_name'] or src.name)}"
            dst=FILES_DIR/f"sprawa_{d['case_id']}"/restored_name
            tx.copy(src,dst)
            if d['stored_name']: tx.retire(FILES_DIR/f"sprawa_{d['case_id']}"/d['stored_name'])
            con.execute("""UPDATE documents SET stored_name=?,original_name=?,file_hash=?,title=?,description=?,
                           extracted_text='',indexed_at='',ocr_status='kolejka',updated_by=? WHERE id=?""",
                        (restored_name,v['original_name'],v['file_hash'],v['title'],v['description'],author,did))
            audit(con,d['case_id'],'document',did,'Przywrócono wersję pliku',f"Wersja v{v['version_no']}: {_change_value(v['original_name'])}",author)
            cid=d['case_id']
        enqueue_document_index(did)
        self.redirect(f'/document/{did}/edit')


    def document_add(self,cid,f,files):
        FILES_DIR = self.rk_runtime.FILES_DIR
        PLEADING_DOC_TYPES = self.rk_runtime.PLEADING_DOC_TYPES
        _change_value = self.rk_runtime._change_value
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        if not self.ensure_case_editable(cid): return
        title=f.get('title','').strip(); stored=''; original=''; a=self.current_author(f); data=None
        try: parent_id=int(f.get('parent_document_id') or 0) or None
        except Exception: parent_id=None

        if 'file' in files and isinstance(files['file'], tuple) and files['file'][0]:
            original=safe_filename(files['file'][0]); data=files['file'][1]
            h=sha256_bytes(data)
            with db() as con:
                dup=con.execute("""SELECT d.id,d.title,d.case_id,c.title case_title,c.signature,c.internal_signature
                                   FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.file_hash=? LIMIT 1""",(h,)).fetchone()
            if dup and not f.get('allow_duplicate'):
                label=primary_signature_text(dup['case_id'],dup['signature'],dup['internal_signature'])
                body=f"<div class='conflict-box'><h1>Identyczny dokument już istnieje</h1><p>Ten sam plik jest już podpięty jako <b>{esc(dup['title'])}</b> w sprawie <a href='/case/{dup['case_id']}'>{esc(label)}</a>.</p><p>Jeśli to celowe, wróć i zaznacz „Zezwól na identyczny plik”.</p><a class='btn' href='/case/{cid}#documents'>Wróć do dokumentów</a></div>"
                return self.send_html(layout('Wykryto duplikat',body,'documents'),409)
            folder=FILES_DIR/f"sprawa_{cid}"; folder.mkdir(parents=True,exist_ok=True)
            stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"

        attachment_files=files.get('attachments[]',[]) if isinstance(files,dict) else []
        if isinstance(attachment_files,tuple):
            attachment_files=[attachment_files]

        indexed_ids=[]
        with document_transaction(db, FILES_DIR) as (con, tx):
            if data is not None: tx.write(folder/stored,data)
            dtype=f.get('doc_type','Inne'); dstatus=f.get('doc_status','Aktywny')
            if parent_id: dtype='Załącznik'
            ddate=f.get('doc_date',''); rdate=f.get('received_date',''); delivered=f.get('delivered_date','')
            try: linked=int(f.get('linked_task_id') or 0) or None
            except Exception: linked=None
            if linked and not con.execute('SELECT 1 FROM tasks WHERE id=? AND case_id=?',(linked,cid)).fetchone(): linked=None
            if parent_id and not con.execute("SELECT 1 FROM documents WHERE id=? AND case_id=?",(parent_id,cid)).fetchone():
                parent_id=None
            cur=con.execute("""INSERT INTO documents(case_id,doc_date,received_date,delivered_date,doc_type,doc_status,title,description,
                               sender,document_author,tags,linked_task_id,stored_name,original_name,parent_document_id,attachment_order,
                               created_by,updated_by)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (cid,ddate,rdate,delivered,dtype,dstatus,title,f.get('description','').strip(),
                             f.get('sender','').strip(),f.get('document_author','').strip(),f.get('tags','').strip(),linked,
                             stored,original,parent_id,0,a,a))
            doc_id=cur.lastrowid
            if data is not None:
                con.execute("UPDATE documents SET file_hash=?,ocr_status='kolejka' WHERE id=?",(sha256_bytes(data),doc_id))
                indexed_ids.append(doc_id)

            # Pliki wybrane w polu „Załączniki do pisma” są automatycznie dziećmi dokumentu głównego.
            if not parent_id:
                folder=FILES_DIR/f"sprawa_{cid}"; folder.mkdir(parents=True,exist_ok=True)
                for order,item in enumerate(attachment_files,1):
                    if not item or not item[0]:
                        continue
                    aname=safe_filename(item[0]); adata=item[1]
                    astored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{aname}"
                    tx.write(folder/astored,adata)
                    atitle=Path(aname).stem or f"Załącznik {order}"
                    acur=con.execute("""INSERT INTO documents(case_id,doc_date,received_date,delivered_date,doc_type,doc_status,title,description,
                                       sender,document_author,tags,linked_task_id,stored_name,original_name,parent_document_id,attachment_order,
                                       created_by,updated_by,file_hash,ocr_status)
                                       VALUES(?,?,?,?,?,'Aktywny',?,'',?,?,?,?,?,?,?,?,?,?,?,'kolejka')""",
                                    (cid,ddate,rdate,delivered,'Załącznik',atitle,f.get('sender','').strip(),
                                     f.get('document_author','').strip(),'załącznik',linked,astored,aname,doc_id,order,a,a,sha256_bytes(adata)))
                    indexed_ids.append(acur.lastrowid)

            details=(f"Tytuł: {_change_value(title)}\nRodzaj: {_change_value(dtype)}\nStatus: {_change_value(dstatus)}"
                     f"\nData dokumentu: {_change_value(ddate)}\nData wpływu: {_change_value(rdate)}\nData doręczenia: {_change_value(delivered)}")
            if parent_id:
                pdoc=con.execute("SELECT title FROM documents WHERE id=?",(parent_id,)).fetchone()
                details+=f"\nZałącznik do: {_change_value(pdoc['title'] if pdoc else parent_id)}"
            if attachment_files and not parent_id:
                details+=f"\nZałączniki: {len([x for x in attachment_files if x and x[0]])}"
            if original: details += f"\nPlik: {_change_value(original)}"
            action='Dodano pismo' if dtype in PLEADING_DOC_TYPES else ('Dodano załącznik' if parent_id else 'Dodano dokument')
            audit(con,cid,'document',doc_id,action,details,a)
        for iid in indexed_ids:
            enqueue_document_index(iid)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f'/case/{cid}')


    def document_delete(self,did,f):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        move_to_trash = self.rk_runtime.move_to_trash
        with db() as con:
            shared=con.execute("SELECT 1 FROM document_case_links WHERE document_id=? LIMIT 1",(did,)).fetchone()
            if shared:
                body=f"<div class='card'><h1>Dokument jest współdzielony</h1>" + \
                    f"<p>Najpierw odłącz go od dodatkowych spraw. Oryginalny plik nie został usunięty.</p>" + \
                    f"<a class='btn primary' href='/document/{did}/links'>Powiązania dokumentu</a></div>"
                return self.send_html(layout("Dokument współdzielony",body,"documents"),409)
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        with db() as con:
            row=con.execute("SELECT case_id FROM documents WHERE id=?",(did,)).fetchone(); cid=row['case_id'] if row else cid
            children=con.execute("SELECT id FROM documents WHERE parent_document_id=? ORDER BY attachment_order,id",(did,)).fetchall()
            for ch in children:
                move_to_trash(con,'document',ch['id'],a)
            move_to_trash(con,'document',did,a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f'/case/{cid}?tab=documents')


    def document_missing_page(self,d,message=''):
        document_state = self.rk_runtime.document_state
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        row_get = self.rk_runtime.row_get
        did=d['id']; state,p,why=document_state(d)
        case_label=primary_signature_text(d['case_id'],row_get(d,'signature',''),row_get(d,'internal_signature',''))
        msg=f"<div class='error'>{esc(message)}</div>" if message else ''
        path_info=esc(str(p)) if p else '—'
        body=f"""<div class='topbar'><div><h1>Nie znaleziono pliku dokumentu</h1><div class='sub'>{esc(case_label)} · {esc(d['title'])}</div></div><a class='btn' href='/case/{d['case_id']}#documents'>← Wróć</a></div>{msg}
        <div class='card'><div class='error'><b>Dokument jest zapisany w bazie, ale pliku nie można otworzyć.</b><br>{esc(why)}</div>
        <p class='small muted'>Oczekiwana lokalizacja: {path_info}</p>
        <h2>Wskaż plik ponownie</h2><p>Wybierz właściwy plik. RK KANCELARIA skopiuje go z powrotem do bezpiecznego katalogu dokumentów i zachowa rekord sprawy.</p>
        <form method='post' enctype='multipart/form-data' action='/document/{did}/relocate'><input type='file' name='file' required><label style='font-weight:500'><input style='width:auto' type='checkbox' name='keep_original_name' value='1' checked> Zachowaj dotychczasową nazwę dokumentu w bazie</label><button class='btn primary'>Wskaż i przywróć plik</button></form></div>"""
        self.send_html(layout('Brak pliku dokumentu',body,'documents'),404)


    def _preview_text_now(self,d,p,ext):
        db = self.rk_runtime.db
        extract_document_text = self.rk_runtime.extract_document_text
        log_app_exception = self.rk_runtime.log_app_exception
        row_get = self.rk_runtime.row_get
        existing=(row_get(d,'extracted_text','') or '').strip()
        if existing: return existing,row_get(d,'ocr_status','') or 'indeks'
        if ext not in {'.docx','.xlsx','.xlsm','.txt','.md','.csv','.log','.rtf'}:
            return '',row_get(d,'ocr_status','') or 'brak indeksu'
        try:
            data=p.read_bytes(); text,used,status,lang=extract_document_text(d['original_name'] or p.name,data,force_ocr=False)
            if text:
                with db() as con:
                    con.execute("UPDATE documents SET extracted_text=?,indexed_at=CURRENT_TIMESTAMP,ocr_used=?,ocr_status=?,ocr_language=? WHERE id=?",(text[:5_000_000],used,status,lang,d['id']))
                    try:
                        con.execute('DELETE FROM document_fts WHERE document_id=?',(d['id'],))
                        con.execute('INSERT INTO document_fts(document_id,case_id,title,filename,body) VALUES(?,?,?,?,?)',(d['id'],d['case_id'],d['title'],d['original_name'],text[:5_000_000]))
                    except sqlite3.DatabaseError: pass
            return text,status
        except Exception as exc:
            log_app_exception(f'/document/{d["id"]}/preview-text',exc); return '',f'błąd podglądu: {exc}'


    def document_view(self,did,qs=None):
        DESKTOP_MODE = self.rk_runtime.DESKTOP_MODE
        LOCAL_MODE = self.rk_runtime.LOCAL_MODE
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        doc_workspace_panel = self.rk_runtime.doc_workspace_panel
        document_state = self.rk_runtime.document_state
        layout = self.rk_runtime.layout
        linked_records_panel = self.rk_runtime.linked_records_panel
        log_app_exception = self.rk_runtime.log_app_exception
        primary_signature_text = self.rk_runtime.primary_signature_text
        render_preview = self.rk_runtime.render_preview
        row_get = self.rk_runtime.row_get
        with db() as con:
            d=con.execute("SELECT d.*,c.title case_title,c.signature,c.internal_signature,c.status case_status,c.closed_edit_unlocked FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?",(did,)).fetchone()
            parent=con.execute("SELECT id,title FROM documents WHERE id=?",(row_get(d,'parent_document_id',0),)).fetchone() if d and row_get(d,'parent_document_id',0) else None
            children=con.execute("SELECT id,title,original_name,stored_name FROM documents WHERE parent_document_id=? ORDER BY attachment_order,id",(did,)).fetchall() if d else []
        if not d: return self.send_error(404)
        state,p,why=document_state(d)
        if state!='ok' or not p: return self.document_missing_page(d,why)
        ext=Path(d['original_name'] or p.name).suffix.lower(); case_label=primary_signature_text(d['case_id'],d['signature'],d['internal_signature'])
        meta=f"{esc(d['doc_type'])} · status: {esc(d['doc_status'])} · data: {fmt_date(d['doc_date'])} · wpływ: {fmt_date(d['received_date'])} · doręczenie: {fmt_date(row_get(d,'delivered_date',''))}"; extra_meta=' · '.join(x for x in [f"nadawca: {esc(row_get(d,'sender',''))}" if row_get(d,'sender','') else '',f"autor: {esc(row_get(d,'document_author',''))}" if row_get(d,'document_author','') else '',f"tagi: {esc(row_get(d,'tags',''))}" if row_get(d,'tags','') else ''] if x); meta += ((' · '+extra_meta) if extra_meta else '')
        desktop_actions=''
        if DESKTOP_MODE and LOCAL_MODE:
            desktop_actions=f"<form method='post' action='/document/{did}/open-default' style='display:inline'><button class='btn'>Otwórz w programie domyślnym</button></form> <form method='post' action='/document/{did}/open-folder' style='display:inline'><button class='btn'>Otwórz folder dokumentu</button></form>"
        editable=True
        edit_action=f"<a class='btn' href='/document/{did}/edit'>Edytuj / dodaj załączniki</a>" if editable else ''
        toolbar=f"<a class='btn' href='/case/{d['case_id']}?tab=documents'>← Wróć do sprawy</a> <a class='btn' href='/documents'>Dokumenty</a> {edit_action} <a class='btn primary' href='/document/{did}/download'>Pobierz</a> {desktop_actions}"
        toolbar += f" <a class='btn' href='/document/{did}/links'>Powiązania spraw</a> <a class='btn' href='/quick-add?case_id={d['case_id']}'>+ Dodaj w tej sprawie</a>"
        toolbar += (f" <form method='post' action='/workflow/analyze/document/{did}' "
                    "style='display:inline'><button class='btn primary'>Zaproponuj czynności</button></form>"
                    " <a class='btn' href='/workflow'>Centrum decyzji</a>")
        toolbar += f" <a class='btn' href='/correspondence/new?case_id={d['case_id']}&document_id={did}'>Zarejestruj korespondencję</a>"
        max_chars=160_000; bodytxt,status=self._preview_text_now(d,p,ext)
        def text_preview(label):
            if not bodytxt:
                return f"<div class='card'><h2>{esc(label)}</h2><p>Nie udało się przygotować podglądu tego formatu.</p><p class='small muted'>Stan indeksu/OCR: {esc(status)}. Oryginał pozostaje dostępny przez „Pobierz” lub „Otwórz w programie domyślnym”.</p></div>"
            shown=bodytxt[:max_chars]; tail=(f"<div class='notice' style='margin-top:12px'>Podgląd ograniczono do {max_chars:,} znaków dla stabilności. Oryginał nie został zmieniony.</div>" if len(bodytxt)>max_chars else '')
            return f"<div class='doc-text-preview'><div class='small muted' style='margin-bottom:12px'>{esc(label)}</div><pre style='white-space:pre-wrap;word-break:break-word;margin:0;font:15px/1.5 Georgia,serif'>{esc(shown)}</pre>{tail}</div>"
        if ext=='.pdf':
            try:
                import fitz
                doc=fitz.open(str(p)); pages=len(doc); doc.close()
                if pages<1: raise ValueError('PDF nie zawiera stron')
                preview=f"""<div class='card pdf-preview'><div class='case-control-bar' style='justify-content:center;margin-bottom:10px'>
                <button class='btn' type='button' onclick='rkPrevPage()'>‹ Poprzednia</button><label>Strona <input id='rkPdfPageInput' type='number' min='1' max='{pages}' value='1' style='width:76px;padding:6px'></label><span class='pill'>z {pages}</span><button class='btn' type='button' onclick='rkGoPage()'>Idź</button><button class='btn' type='button' onclick='rkNextPage()'>Następna ›</button>
                <button class='btn small' type='button' onclick='rkZoom(-.2)'>−</button><span id='rkZoomLabel' class='pill'>100%</span><button class='btn small' type='button' onclick='rkZoom(.2)'>+</button></div>
                <div style='text-align:center;overflow:auto;max-height:calc(100vh - 300px);background:#e7ece9;padding:12px;border-radius:8px'><img id='rkPdfPage' src='/document/{did}/page/1?zoom=1' style='max-width:none;width:auto;height:auto;box-shadow:0 3px 15px rgba(0,0,0,.18)' onerror="this.style.display='none';document.getElementById('rkPdfError').style.display='block'"></div>
                <div id='rkPdfError' class='error' style='display:none;margin-top:10px'>Nie udało się wyrenderować tej strony PDF. Dokument może być uszkodzony lub nietypowo zakodowany. Użyj „Pobierz” albo „Otwórz w programie domyślnym”.</div>
                <script>let rkPage=1,rkPages={pages},rkScale=1; function rkShow(){{let i=document.getElementById('rkPdfPageInput');rkPage=Math.max(1,Math.min(rkPages,parseInt(i.value||rkPage)));i.value=rkPage;let img=document.getElementById('rkPdfPage');img.style.display='inline-block';document.getElementById('rkPdfError').style.display='none';img.src='/document/{did}/page/'+rkPage+'?zoom='+rkScale.toFixed(1);document.getElementById('rkZoomLabel').textContent=Math.round(rkScale*100)+'%';}} function rkPrevPage(){{if(rkPage>1){{rkPage--;document.getElementById('rkPdfPageInput').value=rkPage;rkShow();}}}} function rkNextPage(){{if(rkPage<rkPages){{rkPage++;document.getElementById('rkPdfPageInput').value=rkPage;rkShow();}}}} function rkGoPage(){{rkShow();}} function rkZoom(d){{rkScale=Math.max(.6,Math.min(2.4,rkScale+d));rkShow();}}</script></div>"""
            except Exception as exc:
                log_app_exception(f'/document/{did}/pdf-open',exc); preview=f"<div class='error'><b>Nie można otworzyć PDF w podglądzie.</b><br>{esc(str(exc))}</div>"+text_preview('Tekst odzyskany z PDF / OCR')
        else:
            preview=render_preview(p,d['original_name'] or p.name,f'/document/{did}/file',
                pdf_pages_base=f'/document/{did}/page',image_url=f'/preview/document/{did}/image')
        family_html=''
        if parent:
            family_html=f"<div class='card document-family'><span class='attachment-label'>📎 Załącznik</span> do pisma: <a href='/document/{parent['id']}/open'><b>{esc(parent['title'])}</b></a></div>"
        elif children:
            attachment_rows=[]
            for ch in children:
                file_note=esc(ch['original_name'] or 'bez pliku')
                attachment_rows.append(f"<div class='document-attachment-item'><span>📎 <a href='/document/{ch['id']}/open'><b>{esc(ch['title'])}</b></a><small class='muted'> · {file_note}</small></span><a class='btn small' href='/document/{ch['id']}/open'>Otwórz</a></div>")
            family_html=f"<div class='card document-family'><h2>Załączniki ({len(children)})</h2><div class='document-attachment-list'>{''.join(attachment_rows)}</div></div>"
        body=f"<div class='topbar'><div><h1>{esc(d['title'])}</h1><div class='sub'>{esc(case_label)} · {meta}</div></div><div class='case-control-bar'>{toolbar}</div></div>{family_html}{preview}"
        extra_css="<style>.doc-native-view{border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#fff}.doc-text-preview{background:#fff;border:1px solid var(--line);border-radius:10px;padding:28px;max-width:1200px;margin:0 auto;max-height:calc(100vh - 250px);overflow:auto;box-shadow:0 2px 10px rgba(0,0,0,.04)}.pdf-preview{min-height:420px}</style>"
        with db() as con:
            readonly = case_read_only(con, d['case_id'])
            context_panel = doc_workspace_panel(con, d, readonly)
            linked = linked_records_panel(con,'document',d)
        # Bez zmian w danych dokumentów, oryginalnym podglądzie i relacjach.
        body = f'<div class="rk-ux-document-grid"><div class="rk-ux-main">{body}</div>{context_panel}</div>' + linked
        # RK_NEXT_RC1: nie modyfikuje OCR, bazy ani plików. Weryfikacja ograniczona do tej samej sprawy.
        try:
            from rk_domains.rk_next.document_check import check_case, panel
            source = dict(d)
            source['extracted_text'] = bodytxt or source.get('extracted_text') or ''
            with db() as con:
                check_html = panel(check_case(con, source))
            body += check_html
        except Exception as exc:
            log_app_exception('/document/check', exc)
            body += "<div class='card'>RK DOCUMENT CHECK: weryfikacja niedostępna.</div>"
        self.send_html(layout('Podgląd dokumentu',extra_css+body,'documents'))


    def document_file(self,did,download=False):
        db = self.rk_runtime.db
        document_state = self.rk_runtime.document_state
        layout = self.rk_runtime.layout
        serve_local_file = self.rk_runtime.serve_local_file
        with db() as con: d=con.execute("SELECT * FROM documents WHERE id=?",(did,)).fetchone()
        if not d: return self.send_error(404)
        state,p,why=document_state(d)
        if state!='ok' or not p:
            if download: return self.send_html(layout('Brak pliku',f"<div class='card'><h1>Nie można pobrać dokumentu</h1><p>{esc(why)}</p><a class='btn' href='/document/{did}/open'>Przejdź do naprawy pliku</a></div>",'documents'),404)
            return self.send_error(404,why)
        return serve_local_file(self,p,d['original_name'] or p.name,download=download)


    def document_relocate(self,did,f,files):
        FILES_DIR = self.rk_runtime.FILES_DIR
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        log_app_exception = self.rk_runtime.log_app_exception
        a=self.current_author(f)
        with db() as con: d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone()
        if not d: return self.send_error(404)
        uploaded=files.get('file')
        if not uploaded or not uploaded[1]: return self.document_missing_page(d,'Nie wybrano pliku.')
        original=safe_filename(uploaded[0] or d['original_name'] or 'dokument'); data=uploaded[1]
        if not data: return self.document_missing_page(d,'Wybrany plik jest pusty.')
        folder=FILES_DIR/f"sprawa_{d['case_id']}"; folder.mkdir(parents=True,exist_ok=True); display_name=(d['original_name'] if f.get('keep_original_name') and d['original_name'] else original); stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"
        with document_transaction(db, FILES_DIR) as (con, tx):
            tx.write(folder/stored,data)
            con.execute("UPDATE documents SET stored_name=?,original_name=?,file_hash=?,extracted_text='',indexed_at='',ocr_status='kolejka',updated_by=? WHERE id=?",(stored,display_name,sha256_bytes(data),a,did)); audit(con,d['case_id'],'document',did,'Przywrócono / wskazano plik dokumentu',display_name,a)
        enqueue_document_index(did); self.redirect(f'/document/{did}/open')


    def document_open_default(self,did,f):
        DESKTOP_MODE = self.rk_runtime.DESKTOP_MODE
        LOCAL_MODE = self.rk_runtime.LOCAL_MODE
        db = self.rk_runtime.db
        document_state = self.rk_runtime.document_state
        layout = self.rk_runtime.layout
        if not (DESKTOP_MODE and LOCAL_MODE): return self.send_html(layout('Funkcja lokalna',"<div class='card'><h1>Otwieranie lokalne niedostępne</h1><p>Ta funkcja działa tylko w aplikacji Desktop na komputerze, na którym znajdują się dokumenty.</p></div>",'documents'),409)
        with db() as con: d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone()
        if not d: return self.send_error(404)
        state,p,why=document_state(d)
        if state!='ok' or not p: return self.document_missing_page(d,why)
        ok,msg=open_in_default_app(p)
        if not ok: return self.send_html(layout('Nie można otworzyć',f"<div class='card'><h1>Nie udało się otworzyć dokumentu</h1><p>{esc(msg)}</p><a class='btn' href='/document/{did}/open'>Wróć</a></div>",'documents'),500)
        self.redirect(f'/document/{did}/open')


    def document_open_folder(self,did,f):
        DESKTOP_MODE = self.rk_runtime.DESKTOP_MODE
        FILES_DIR = self.rk_runtime.FILES_DIR
        LOCAL_MODE = self.rk_runtime.LOCAL_MODE
        db = self.rk_runtime.db
        document_state = self.rk_runtime.document_state
        layout = self.rk_runtime.layout
        if not (DESKTOP_MODE and LOCAL_MODE): return self.send_html(layout('Funkcja lokalna',"<div class='card'><h1>Otwieranie folderu niedostępne</h1><p>Ta funkcja działa tylko lokalnie w Desktop.</p></div>",'documents'),409)
        with db() as con: d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone()
        if not d: return self.send_error(404)
        state,p,why=document_state(d)
        if p is None: p=FILES_DIR/f"sprawa_{d['case_id']}"/safe_filename(d['original_name'] or 'dokument')
        target=p if p.exists() else p.parent
        try:
            if target.is_dir():
                if os.name=='nt': subprocess.Popen(['explorer.exe',str(target)],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)); ok,msg=True,''
                elif sys.platform=='darwin': subprocess.Popen(['open',str(target)]); ok,msg=True,''
                else: subprocess.Popen(['xdg-open',str(target)]); ok,msg=True,''
            else: ok,msg=open_containing_folder(target)
        except Exception as exc: ok,msg=False,str(exc)
        if not ok: return self.send_html(layout('Nie można otworzyć folderu',f"<div class='card'><h1>Nie udało się otworzyć folderu</h1><p>{esc(msg)}</p></div>",'documents'),500)
        self.redirect(f'/document/{did}/open')


    def documents_page(self,qs):
        return self.caseflow_documents(qs)


    def ocr_install_start(self,f):
        BASE_DIR = self.rk_runtime.BASE_DIR
        OCR_SETUP_SCRIPT = self.rk_runtime.OCR_SETUP_SCRIPT
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        if not self.require_admin(): return
        if os.name!='nt': return self.security_page('Automatyczna instalacja OCR jest przygotowana dla Windows. Na serwerze Linux zainstaluj tesseract-ocr + język polski z repozytorium systemu.')
        if not OCR_SETUP_SCRIPT.exists(): return self.security_page('Brakuje pliku ocr_setup.py w katalogu programu.')
        try:
            flags=getattr(subprocess,'CREATE_NEW_CONSOLE',0)
            subprocess.Popen([sys.executable,str(OCR_SETUP_SCRIPT),'--interactive'],cwd=str(BASE_DIR),creationflags=flags)
            with db() as con:
                immutable_audit(con,None,'ocr',None,'Uruchomiono instalator OCR','Tesseract + modele pol/eng',self.current_author(f))
        except Exception as exc:
            return self.security_page(f'Nie udało się uruchomić instalatora OCR: {exc}')
        return self.security_page('Instalator OCR został uruchomiony w osobnym oknie. Po jego zakończeniu wróć tutaj i użyj „Przebuduj indeks + OCR”.')


    def document_pdf_page(self,did,page_no):
        """Render jednej strony PDF do PNG z limitem pamięci i skalą."""
        db = self.rk_runtime.db
        document_state = self.rk_runtime.document_state
        log_app_exception = self.rk_runtime.log_app_exception
        with db() as con: d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone()
        if not d: return self.send_error(404)
        state,p,why=document_state(d)
        if state!='ok' or not p or Path(d['original_name'] or p.name).suffix.lower()!='.pdf': return self.send_error(404)
        try:
            q=parse_qs(urlparse(self.path).query); zoom=float((q.get('zoom') or ['1'])[0]); zoom=max(.6,min(2.4,zoom))
        except Exception: zoom=1.0
        try:
            import fitz
            doc=fitz.open(str(p))
            if len(doc)<1: raise ValueError('PDF nie zawiera stron')
            idx=max(0,min(int(page_no)-1,len(doc)-1)); page=doc.load_page(idx); scale=(130/72)*zoom
            est=(page.rect.width*scale)*(page.rect.height*scale)
            if est>12_000_000: scale*=(12_000_000/est)**0.5
            pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False); data=pix.tobytes('png'); doc.close()
        except Exception as exc:
            log_app_exception(f'/document/{did}/page/{page_no}',exc); return self.send_error(422,'Nie udało się wyrenderować strony PDF.')
        self.send_response(200); self.send_header('Content-Type','image/png'); self.send_header('Cache-Control','private, max-age=120'); self.send_header('Content-Length',str(len(data))); self.end_headers()
        try: self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,OSError): pass


    def unified_preview_asset(self,kind,rid,part,page_no=None):
        # Każda trasa trafia tutaj dopiero po require_auth() w do_GET.
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        FILES_DIR = self.rk_runtime.FILES_DIR
        db = self.rk_runtime.db
        document_state = self.rk_runtime.document_state
        serve_pdf_page = self.rk_runtime.serve_pdf_page
        serve_tiff_as_png = self.rk_runtime.serve_tiff_as_png
        verified_data=None
        if kind=='document':
            with db() as con: d=con.execute('SELECT * FROM documents WHERE id=?',(rid,)).fetchone()
            if not d:return self.send_error(404)
            state,p,_=document_state(d)
            if state!='ok':return self.send_error(404)
            name=d['original_name'] or p.name
        elif kind=='draft':
            with db() as con: d=con.execute('SELECT stored_name,original_name,file_hash FROM writing_projects WHERE id=?',(rid,)).fetchone()
            if not d or not d['stored_name']:return self.send_error(404)
            stored=d['stored_name']
            if Path(stored).name!=stored:return self.send_error(404)
            from rk_core.recovery23 import verified_draft_bytes
            p=DRAFTS_DIR/stored
            verified_data=verified_draft_bytes(DRAFTS_DIR,stored,d['file_hash'])
            name=d['original_name'] or p.name
        elif kind=='inbox':
            with db() as con: d=con.execute('SELECT stored_name,original_name,status FROM inbox_items WHERE id=?',(rid,)).fetchone()
            if not d or d['status']!='pending' or not d['stored_name']:return self.send_error(404)
            stored=d['stored_name']
            folder=(FILES_DIR/'_inbox').resolve()
            if Path(stored).name!=stored:return self.send_error(404)
            p=(folder/stored).resolve()
            if p.parent!=folder or not p.is_file():return self.send_error(404)
            name=d['original_name'] or p.name
        else:return self.send_error(404)
        ext=Path(name).suffix.lower()
        if part=='page' and ext=='.pdf' and page_no:
            return serve_pdf_page(self,p,page_no,verified_data=verified_data) if verified_data is not None else serve_pdf_page(self,p,page_no)
        if part=='image' and ext in {'.tif','.tiff'}:
            return serve_tiff_as_png(self,p,verified_data=verified_data) if verified_data is not None else serve_tiff_as_png(self,p)
        return self.send_error(404)


    def reindex_documents(self,f):
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        immutable_audit = self.rk_runtime.immutable_audit
        if not self.require_admin(): return
        with db() as con:
            rows=con.execute("SELECT id FROM documents WHERE stored_name<>'' ORDER BY id").fetchall()
            immutable_audit(con,None,'document_index',None,'Dodano dokumenty do kolejki indeksowania + OCR',f'Elementów: {len(rows)}',self.current_author(f))
        for r in rows: enqueue_document_index(r['id'],force_ocr=True)
        self.redirect('/search?reindexed=1')

