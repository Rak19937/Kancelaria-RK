"""HTTP adapter for search; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
from urllib.parse import quote
from urllib.parse import urlparse

class SearchHTTPMixin:
    rk_required_services = ('current_request_user', 'db', 'fulltext_document_search', 'internal_signature_text', 'layout', 'primary_signature_text')

    def saved_views_page(self):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        u=current_request_user(); uid=u['id'] if u else 0
        with db() as con:
            rows=con.execute("SELECT * FROM saved_views WHERE user_id=? ORDER BY created_at DESC,id DESC",(uid,)).fetchall()
        cards=[]
        for r in rows:
            cards.append(f"<div class='saved-view-card'><a class='case-link' href='{esc(r['target'])}'>{esc(r['name'])}</a><div class='small muted'>{esc(r['target'])}</div><form method='post' action='/view/{r['id']}/delete' onsubmit=\"return confirm('Usunąć zapisany widok?');\"><button class='btn small danger'>Usuń</button></form></div>")
        body=f"""<div class='topbar'><div><h1>Moje widoki</h1><div class='sub'>Zapisane filtry spraw i zadań. Każdy użytkownik ma własną listę.</div></div><div><a class='btn' href='/cases'>Sprawy</a> <a class='btn' href='/tasks'>Zadania</a></div></div><div class='saved-view-grid'>{''.join(cards) or '<div class="card empty">Nie masz jeszcze zapisanych widoków. Otwórz Sprawy albo Zadania, ustaw filtr i kliknij „Zapisz widok”.</div>'}</div>"""
        self.send_html(layout('Moje widoki',body,'views'))


    def saved_view_save(self,f):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        u=current_request_user(); uid=u['id'] if u else 0
        name=(f.get('name') or '').strip()[:80]
        target=(f.get('target') or '').strip()
        parsed=urlparse(target)
        allowed={'/cases','/cases/closed','/tasks','/documents','/drafts','/history','/today'}
        if not name or parsed.path not in allowed or not target.startswith('/'):
            return self.redirect('/views')
        with db() as con:
            con.execute("INSERT INTO saved_views(user_id,name,target) VALUES(?,?,?) ON CONFLICT(user_id,name) DO UPDATE SET target=excluded.target,created_at=CURRENT_TIMESTAMP",(uid,name,target))
        back=(f.get('return_to') or '').strip()
        self.redirect(back if back.startswith('/') else '/views')


    def saved_view_delete(self,vid,f):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        u=current_request_user(); uid=u['id'] if u else 0
        with db() as con:
            con.execute("DELETE FROM saved_views WHERE id=? AND user_id=?",(vid,uid))
        self.redirect('/views')


    def _save_view_form(self, target: str) -> str:
        parsed=urlparse(target)
        if parsed.path not in {'/cases','/cases/closed','/tasks','/documents','/drafts','/history','/today'}:
            return ''
        return f"<form method='post' action='/view/save' class='save-view-form'><input type='hidden' name='target' value='{esc(target)}'><input type='hidden' name='return_to' value='{esc(target)}'><input name='name' required maxlength='80' placeholder='Nazwa widoku'><button class='btn small'>☆ Zapisz widok</button></form>"


    def tags_page(self,qs):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        q=(qs.get('q') or [''])[0].strip(); like=f"%{q}%"
        with db() as con:
            if q:
                rows=con.execute("SELECT t.name,COUNT(ct.case_id) cnt FROM tags t LEFT JOIN case_tags ct ON ct.tag_id=t.id WHERE t.name LIKE ? GROUP BY t.id,t.name ORDER BY t.name",(like,)).fetchall()
            else:
                rows=con.execute("SELECT t.name,COUNT(ct.case_id) cnt FROM tags t LEFT JOIN case_tags ct ON ct.tag_id=t.id GROUP BY t.id,t.name ORDER BY t.name").fetchall()
        items=''.join(f"<tr><td><a class='tag' href='/cases?tag={quote(r['name'])}'>{esc(r['name'])}</a></td><td>{r['cnt']}</td><td><a class='btn small' href='/cases?tag={quote(r['name'])}'>Pokaż sprawy</a></td></tr>" for r in rows) or '<tr><td colspan=3>Brak tagów.</td></tr>'
        body=f"""<div class='topbar'><div><h1>Tagi</h1><div class='sub'>Wyszukuj tagi i przechodź do wszystkich spraw oznaczonych danym tagiem.</div></div></div><div class='card'><form class='searchbar'><input name='q' value='{esc(q)}' placeholder='np. termin, pilne, do analizy'><button class='btn primary'>Szukaj tagu</button></form></div><br><div class='card'><table><tr><th>Tag</th><th>Liczba spraw</th><th></th></tr>{items}</table></div>"""
        self.send_html(layout('Tagi',body,'tags'))


    def search_page(self,qs):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        fulltext_document_search = self.rk_runtime.fulltext_document_search
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        q=(qs.get('q') or [''])[0].strip(); results=[]; text_hits=[]
        if q:
            like=f"%{q}%"
            with db() as con:
                case_matches=con.execute("""SELECT DISTINCT c.* FROM cases c WHERE c.signature LIKE ? OR c.internal_signature LIKE ? OR c.client LIKE ? OR c.title LIKE ? OR c.subject LIKE ? OR c.notes LIKE ? OR c.next_step LIKE ? OR c.waiting_for LIKE ? OR c.created_by LIKE ? OR c.updated_by LIKE ? OR EXISTS (SELECT 1 FROM users u WHERE u.id=c.lead_user_id AND (u.author_name LIKE ? OR u.function LIKE ?)) OR EXISTS (SELECT 1 FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=c.id AND t.name LIKE ?) OR EXISTS (SELECT 1 FROM case_external_signatures es WHERE es.case_id=c.id AND (es.label LIKE ? OR es.signature LIKE ?)) OR EXISTS (SELECT 1 FROM case_entities ce JOIN entities e ON e.id=ce.entity_id WHERE ce.case_id=c.id AND (e.display_name LIKE ? OR e.pesel LIKE ? OR e.nip LIKE ? OR e.krs LIKE ? OR ce.role LIKE ?))""",(like,)*20).fetchall()
                for r in case_matches:
                    primary=primary_signature_text(r['id'],r['signature'],r['internal_signature'])
                    desc=internal_signature_text(r['internal_signature'])+' · '+(r['subject'] or '')
                    results.append(('Sprawa',r['id'],primary if primary!='Bez sygnatury' else r['title'],desc))
                results += [('Podmiot',None,r['display_name'],f"PESEL {r['pesel']} · NIP {r['nip']} · KRS {r['krs']} · {r['email']}") for r in con.execute("SELECT * FROM entities WHERE display_name LIKE ? OR first_name LIKE ? OR last_name LIKE ? OR company_name LIKE ? OR pesel LIKE ? OR nip LIKE ? OR krs LIKE ? OR email LIKE ? OR phone LIKE ?",(like,)*9)]
                results += [('Dodatkowa sygnatura',r['case_id'],f"{r['label']}: {r['signature']}",f"autor: {r['created_by']}") for r in con.execute("SELECT * FROM case_external_signatures WHERE label LIKE ? OR signature LIKE ? OR created_by LIKE ? OR updated_by LIKE ?",(like,)*4)]
                results += [('Strona',r['case_id'],r['name'],f"{r['role']} · {r['case_title']} · autor: {r['created_by']}") for r in con.execute("SELECT p.*,c.title case_title FROM parties p JOIN cases c ON c.id=p.case_id WHERE p.name LIKE ? OR p.role LIKE ? OR p.notes LIKE ? OR p.created_by LIKE ? OR p.updated_by LIKE ?",(like,)*5)]
                results += [('Zdarzenie',r['case_id'],r['title'],f"{fmt_date(r['event_date'])} · {r['description']} · autor: {r['created_by']}") for r in con.execute("SELECT * FROM events WHERE title LIKE ? OR description LIKE ? OR event_type LIKE ? OR created_by LIKE ? OR updated_by LIKE ?",(like,)*5)]
                results += [('Zadanie',r['case_id'],r['title'],f"{fmt_date(r['due_date'])} · {r['depends_on']} · autor: {r['created_by']}") for r in con.execute("SELECT t.* FROM tasks t WHERE t.title LIKE ? OR t.notes LIKE ? OR t.depends_on LIKE ? OR t.created_by LIKE ? OR t.updated_by LIKE ? OR EXISTS (SELECT 1 FROM users u WHERE u.id=t.assigned_user_id AND (u.author_name LIKE ? OR u.function LIKE ?))",(like,)*7)]
                results += [('Dokument',r['id'],r['title'],f"{r['doc_type']} · {r['doc_status']} · dokument: {fmt_date(r['doc_date'])} · wpływ: {fmt_date(r['received_date'])}") for r in con.execute("SELECT * FROM documents WHERE title LIKE ? OR description LIKE ? OR original_name LIKE ? OR doc_type LIKE ? OR doc_status LIKE ? OR doc_date LIKE ? OR received_date LIKE ? OR created_by LIKE ? OR updated_by LIKE ?",(like,)*9)]
                results += [('Notatka',r['case_id'],r['note'][:100],f"{r['created_at']} · autor: {r['author']}") for r in con.execute("SELECT * FROM case_notes WHERE note LIKE ? OR author LIKE ?",(like,like))]
                for r in con.execute("SELECT w.*,c.title case_title FROM writing_projects w LEFT JOIN cases c ON c.id=w.case_id WHERE w.title LIKE ? OR w.content LIKE ? OR w.notes LIKE ? OR w.original_name LIKE ? OR w.doc_type LIKE ? OR w.status LIKE ?",(like,)*6):
                    results.append(('Projekt pisma',r['case_id'],r['title'],f"{r['status']} · {r['doc_type']} · {r['case_title'] or 'bez sprawy'} · autor: {r['created_by']}"))
                text_hits=fulltext_document_search(con,q,100)
        item_parts=[]
        for kind,cid,title,desc in results:
            if kind=='Dokument':
                href=f'/document/{cid}/open'
            elif kind=='Podmiot':
                with db() as con: er=con.execute('SELECT id FROM entities WHERE display_name=? COLLATE NOCASE LIMIT 1',(title,)).fetchone()
                href=f"/entity/{er['id']}" if er else '/entities'
            else: href=f"/case/{cid}" if cid else '#'
            item_parts.append(f"<tr><td><span class='pill'>{esc(kind)}</span></td><td><a class='case-link' href='{href}'>{esc(title)}</a><div class='small muted'>{esc(desc)}</div></td></tr>")
        items=''.join(item_parts) if q else ''
        if q and not results: items='<tr><td colspan=2>Brak wyników w metadanych.</td></tr>'
        hit_parts=[]
        for r in text_hits:
            sn=esc(r['hit_snippet'] or '')
            sn=sn.replace('⟦','<mark>').replace('⟧','</mark>')
            label=primary_signature_text(r['case_id'],r['signature'],r['internal_signature'])
            ocrbadge=" <span class='pill'>OCR</span>" if r['ocr_used'] else ''
            hit_parts.append(f"<div class='entity-card'><div class='small muted'>{esc(label)} · {esc(r['original_name'] or r['doc_type'])}{ocrbadge}</div><h3 style='margin:5px 0'><a href='/document/{r['id']}/open'>{esc(r['title'])}</a></h3><div class='search-snippet'>{sn or '<span class=\"muted\">Znaleziono w indeksie dokumentu.</span>'}</div><div style='margin-top:8px'><a class='btn small' href='/case/{r['case_id']}#documents'>Otwórz sprawę</a> <a class='btn small' href='/document/{r['id']}/open'>Otwórz dokument</a></div></div>")
        reindex_msg="<div class='notice'>Dokumenty dodano do kolejki indeksowania/OCR. Możesz dalej pracować; wyniki pojawią się po przetworzeniu.</div>" if (qs.get('reindexed') or [''])[0]=='1' else ''
        admin=current_request_user() and current_request_user()['role']=='admin'
        reindex_button="<form method='post' action='/admin/reindex-documents' style='display:inline'><button class='btn small'>Przebuduj indeks dokumentów</button></form>" if admin else ''
        body=f"""<div class='topbar'><div><h1>Wyszukiwarka</h1><div class='sub'>Przeszukuje metadane oraz treść PDF/DOCX/TXT i skanów. Skanowane PDF-y oraz obrazy są automatycznie OCR-owane, jeśli lokalny silnik Tesseract jest dostępny.</div></div>{reindex_button}</div>{reindex_msg}<div class='card'><form class='searchbar' method='get'><input id='globalSearchInput' data-global-search autofocus name='q' value='{esc(q)}' placeholder='np. art. 109 kro, nazwisko, fraza z pisma…'><button class='btn primary'>Szukaj</button></form></div>{f'<br><div class="card"><h2>Wyniki w danych: {len(results)}</h2><table>{items}</table></div>' if q else ''}{f'<br><div class="card"><h2>Wyniki w treści dokumentów: {len(text_hits)}</h2><div class="entity-grid">{"".join(hit_parts) or "<div class=\"empty\">Brak trafień w treści zindeksowanych dokumentów.</div>"}</div></div>' if q else ''}"""
        self.send_html(layout('Wyszukiwarka',body,'search'))

