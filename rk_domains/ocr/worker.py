"""One SQLite queue and one worker. The old inbox table is a UI status projection.

Jobs have a generation token: a result from an older file or a requeued job
cannot overwrite the newer record. OCR itself runs outside the data lock and
outside database transactions. A crashed process leaves recoverable jobs.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
from rk_core.data_guard import data_guard
from rk_core.safe_paths import checked_chain, open_regular
from rk_core.failure_diagnostics import report_failure
from rk_domains.inbox.analysis import analyze_letter

_LOCK = threading.Lock()
_WORKER = None
_WAKE = threading.Event()
_STOP = threading.Event()


def _has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def ensure_async_schema(con):
    # Keep the existing inbox state table to preserve old views and importability.
    # It is no longer read to schedule work, except to migrate old queued jobs.
    con.execute('''CREATE TABLE IF NOT EXISTS inbox_analysis_jobs (
        inbox_id INTEGER PRIMARY KEY REFERENCES inbox_items(id) ON DELETE CASCADE,
        state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','processing','ready','error')),
        error TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    con.execute('CREATE INDEX IF NOT EXISTS idx_inbox_jobs_state ON inbox_analysis_jobs(state,inbox_id)')
    con.execute('''CREATE TABLE IF NOT EXISTS rk_ocr_jobs (
        kind TEXT NOT NULL CHECK(kind IN ('document','inbox')),
        record_id INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','processing','ready','error')),
        generation INTEGER NOT NULL DEFAULT 1, force_ocr INTEGER NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(kind,record_id))''')
    con.execute('CREATE INDEX IF NOT EXISTS rk_ocr_waiting ON rk_ocr_jobs(state,updated_at,kind,record_id)')
    for table, kind in (('documents','document'), ('inbox_items','inbox')):
        if _has_table(con,table):
            con.execute(f'''CREATE TRIGGER IF NOT EXISTS rk_ocr_delete_{table} AFTER DELETE ON {table}
                BEGIN DELETE FROM rk_ocr_jobs WHERE kind='{kind}' AND record_id=OLD.id; END''')


    # Persist document jobs in the same transaction that creates or replaces
    # the file reference. Explicit enqueue calls may supersede them but cannot
    # create duplicates because the queue key is (kind, record_id).
    if _has_table(con,'documents'):
        columns={r[1] for r in con.execute('PRAGMA table_info(documents)')}
        if {'stored_name','ocr_status','indexed_at'}.issubset(columns):
            con.execute('''CREATE TRIGGER IF NOT EXISTS rk_ocr_document_insert AFTER INSERT ON documents
                WHEN NEW.stored_name<>'' AND (COALESCE(NEW.indexed_at,'')='' OR NEW.ocr_status IN ('kolejka','w_kolejce'))
                BEGIN INSERT INTO rk_ocr_jobs(kind,record_id,state) VALUES('document',NEW.id,'queued')
                ON CONFLICT(kind,record_id) DO UPDATE SET state='queued',generation=generation+1,error='',updated_at=CURRENT_TIMESTAMP; END''')
            con.execute('''CREATE TRIGGER IF NOT EXISTS rk_ocr_document_replace AFTER UPDATE OF stored_name ON documents
                WHEN NEW.stored_name<>'' AND NEW.stored_name<>COALESCE(OLD.stored_name,'')
                BEGIN INSERT INTO rk_ocr_jobs(kind,record_id,state) VALUES('document',NEW.id,'queued')
                ON CONFLICT(kind,record_id) DO UPDATE SET state='queued',generation=generation+1,error='',updated_at=CURRENT_TIMESTAMP; END''')


def job_state(con, inbox_id):
    return con.execute('SELECT state,error,attempts FROM inbox_analysis_jobs WHERE inbox_id=?',(inbox_id,)).fetchone()


def _enqueue(con, kind, ident, force=False):
    con.execute('''INSERT INTO rk_ocr_jobs(kind,record_id,state,force_ocr) VALUES(?,?,'queued',?)
        ON CONFLICT(kind,record_id) DO UPDATE SET state='queued',generation=generation+1,
        force_ocr=excluded.force_ocr,error='',updated_at=CURRENT_TIMESTAMP''',(kind, int(ident), int(bool(force))))


def queue_job(con, inbox_id):
    ensure_async_schema(con)
    _enqueue(con,'inbox',inbox_id)
    con.execute('''INSERT INTO inbox_analysis_jobs(inbox_id,state,error,updated_at) VALUES(?,'queued','',CURRENT_TIMESTAMP)
        ON CONFLICT(inbox_id) DO UPDATE SET state='queued',error='',updated_at=CURRENT_TIMESTAMP''',(inbox_id,))


def queue_document(con, document_id, force=False):
    if not con.execute("SELECT 1 FROM documents WHERE id=? AND stored_name<>''",(document_id,)).fetchone():
        return False
    _enqueue(con,'document',document_id,force)
    con.execute("UPDATE documents SET ocr_status='kolejka' WHERE id=?",(document_id,))
    return True


def recover_jobs(con):
    ensure_async_schema(con)
    # Import in-flight jobs from old releases, preserving canonical jobs if present.
    con.execute('''INSERT OR IGNORE INTO rk_ocr_jobs(kind,record_id,state,attempts)
        SELECT 'inbox',j.inbox_id,'queued',j.attempts FROM inbox_analysis_jobs j
        JOIN inbox_items i ON i.id=j.inbox_id WHERE j.state IN ('queued','processing') AND i.status='pending' ''')
    if _has_table(con,'documents'):
        con.execute('''INSERT OR IGNORE INTO rk_ocr_jobs(kind,record_id,state)
            SELECT 'document',id,'queued' FROM documents WHERE stored_name<>'' AND ocr_status IN ('kolejka','w_kolejce')''')
        # A document upload can commit just before a crash, before its enqueue.
        con.execute('''UPDATE rk_ocr_jobs SET state='queued',generation=generation+1,force_ocr=0,error='',updated_at=CURRENT_TIMESTAMP
            WHERE kind='document' AND state IN ('ready','error') AND EXISTS
            (SELECT 1 FROM documents d WHERE d.id=record_id AND d.stored_name<>'' AND d.ocr_status='kolejka')''')
    con.execute("UPDATE rk_ocr_jobs SET state='queued',generation=generation+1,updated_at=CURRENT_TIMESTAMP WHERE state='processing'")
    con.execute("UPDATE inbox_analysis_jobs SET state='queued',updated_at=CURRENT_TIMESTAMP WHERE state='processing'")
    # Historical worker could mark explicit extraction failures as ready.
    # Only repair completed jobs; never replace queued or running work.
    if _has_table(con,'documents'):
        con.execute("""UPDATE rk_ocr_jobs SET state='error',error='Nieudany odczyt dokumentu',updated_at=CURRENT_TIMESTAMP
            WHERE kind='document' AND state='ready' AND EXISTS
            (SELECT 1 FROM documents d WHERE d.id=record_id AND d.ocr_status GLOB 'blad_*')""")
    con.execute("""UPDATE rk_ocr_jobs SET state='error',error='Nieudany odczyt dokumentu',updated_at=CURRENT_TIMESTAMP
        WHERE kind='inbox' AND state='ready' AND EXISTS
        (SELECT 1 FROM inbox_items i WHERE i.id=record_id AND i.status='pending' AND i.ocr_status GLOB 'blad_*')""")
    con.execute("""UPDATE inbox_analysis_jobs SET state='error',error='Nieudany odczyt dokumentu',updated_at=CURRENT_TIMESTAMP
        WHERE state='ready' AND EXISTS (SELECT 1 FROM rk_ocr_jobs j WHERE j.kind='inbox' AND j.record_id=inbox_id AND j.state='error')""")


def _claim(app):
    with data_guard(), app.db() as con:
        if _STOP.is_set(): return None
        con.execute('BEGIN IMMEDIATE')
        job=con.execute("SELECT * FROM rk_ocr_jobs WHERE state='queued' ORDER BY updated_at,kind,record_id LIMIT 1").fetchone()
        if not job:
            return None
        j=dict(job); kind=j['kind']; ident=j['record_id']
        if kind=='inbox':
            row=con.execute("SELECT * FROM inbox_items WHERE id=? AND status='pending'",(ident,)).fetchone()
        else:
            row=con.execute("SELECT * FROM documents WHERE id=? AND stored_name<>''",(ident,)).fetchone()
        if not row:
            con.execute('DELETE FROM rk_ocr_jobs WHERE kind=? AND record_id=?',(kind,ident))
            return False
        con.execute("UPDATE rk_ocr_jobs SET state='processing',attempts=attempts+1,updated_at=CURRENT_TIMESTAMP WHERE kind=? AND record_id=?",(kind,ident))
        if kind=='inbox':
            con.execute("UPDATE inbox_analysis_jobs SET state='processing',attempts=attempts+1,updated_at=CURRENT_TIMESTAMP WHERE inbox_id=?",(ident,))
        j['row']=dict(row)
        return j


def _is_current(con, j):
    return con.execute("SELECT 1 FROM rk_ocr_jobs WHERE kind=? AND record_id=? AND generation=? AND state='processing'",
                       (j['kind'],j['record_id'],j['generation'])).fetchone() is not None


def _source(app, j):
    row=j['row']; name=row['stored_name']
    if not name or Path(name).name!=name or '/' in name or '\\' in name:
        raise ValueError('Nieprawidłowa ścieżka źródła OCR')
    root=app.FILES_DIR/('_inbox' if j['kind']=='inbox' else f"sprawa_{int(row['case_id'])}")
    p=root/name
    checked_chain(p)
    return p


def _finish(app, j, result=None, error=None):
    kind=j['kind']; ident=j['record_id']; old=j['row']
    with data_guard(), app.db() as con:
        if _STOP.is_set() or not _is_current(con,j):
            return
        if kind=='inbox':
            row=con.execute("SELECT * FROM inbox_items WHERE id=? AND status='pending'",(ident,)).fetchone()
        else:
            row=con.execute('SELECT * FROM documents WHERE id=?',(ident,)).fetchone()
        if not row or row['stored_name']!=old['stored_name']:
            # The old source has been discarded or replaced; never publish stale OCR.
            con.execute('DELETE FROM rk_ocr_jobs WHERE kind=? AND record_id=?',(kind,ident))
            if kind=='inbox':
                con.execute("UPDATE inbox_analysis_jobs SET state='error',error='Dokument zmieniony lub odrzucony' WHERE inbox_id=?",(ident,))
            elif row and row['stored_name']:
                queue_document(con,ident,bool(j['force_ocr']))
            return
        if result is not None and j.get('fingerprint') is not None:
            try:
                st=_source(app,j).stat(); now=(st.st_size,st.st_mtime_ns,st.st_ctime_ns)
            except (OSError, RuntimeError, ValueError):
                now=None
            if now != j['fingerprint']:
                if kind=='inbox': queue_job(con,ident)
                else: queue_document(con,ident,bool(j['force_ocr']))
                return
        # A returned failure status is an error too, not successful OCR.
        # Do this after generation and source checks, preserving prior bytes,
        # hashes and index on failures (and enabling the existing inbox retry).
        failed_status = result[2] if result is not None and result[2].startswith('blad_') else None
        if error is not None or failed_status is not None:
            state='error'; msg=str(error if error is not None else 'Nieudany odczyt dokumentu: '+failed_status)[:180]
            failure_status=failed_status or 'blad_indeksowania'
            if kind=='document':
                con.execute("UPDATE documents SET ocr_status=? WHERE id=?",(failure_status,ident))
            else:
                con.execute("UPDATE inbox_items SET ocr_status=? WHERE id=? AND status='pending'",(failure_status,ident))
        else:
            state='ready'; msg=''
            extracted,used,status,language,digest,analysis=result
            extracted=extracted[:5_000_000]
            if kind=='inbox':
                con.execute('''UPDATE inbox_items SET extracted_text=?,ocr_used=?,ocr_status=?,ocr_language=?,suggestions_json=? WHERE id=? AND status='pending' ''',
                    (extracted,int(bool(used)),status,language,json.dumps(analysis,ensure_ascii=False),ident))
            else:
                con.execute('''UPDATE documents SET file_hash=?,extracted_text=?,indexed_at=CURRENT_TIMESTAMP,ocr_used=?,ocr_status=?,ocr_language=? WHERE id=?''',
                    (digest,extracted,int(bool(used)),status,language,ident))
                # Missing optional FTS is supported. A real failure in an
                # existing index must roll back instead of reporting success.
                if _has_table(con,'document_fts'):
                    con.execute('DELETE FROM document_fts WHERE document_id=?',(ident,))
                    con.execute('INSERT INTO document_fts(document_id,case_id,title,filename,body) VALUES(?,?,?,?,?)',
                        (ident,row['case_id'],row['title'],row['original_name'],extracted))
        con.execute('UPDATE rk_ocr_jobs SET state=?,error=?,updated_at=CURRENT_TIMESTAMP WHERE kind=? AND record_id=? AND generation=?',
                    (state,msg,kind,ident,j['generation']))
        if kind=='inbox':
            con.execute('UPDATE inbox_analysis_jobs SET state=?,error=?,updated_at=CURRENT_TIMESTAMP WHERE inbox_id=?',(state,msg,ident))


def one_job(app):
    j=_claim(app)
    if j is None:
        return False
    if j is False:
        return True
    try:
        # Read a stable managed file before allowing writes. Slow OCR is outside the lock.
        with data_guard():
            source=_source(app,j); before=source.stat()
            # Same per-file ceiling as snapshot attachments; do not read
            # unbounded or linked external files into the OCR process.
            from rk_core.snapshot_consistency import MAX_MEMBER
            if before.st_size>MAX_MEMBER:raise ValueError('Plik przekracza limit OCR.')
            with open_regular(source) as stream:raw=stream.read(MAX_MEMBER+1)
            if len(raw)>MAX_MEMBER:raise ValueError('Plik przekracza limit OCR.')
            after=source.stat()
            j['fingerprint']=(before.st_size,before.st_mtime_ns,before.st_ctime_ns)
            if j['fingerprint'] != (after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise RuntimeError('Plik zmienił się w czasie odczytu OCR')
        if not raw:
            raise ValueError('Pusty plik źródłowy')
        filename=j['row']['original_name'] or j['row']['stored_name']
        if j['kind']=='document':
            extracted,used,status,language=app.extract_document_text(filename,raw,force_ocr=bool(j['force_ocr']))
        else:
            extracted,used,status,language=app.extract_document_text(filename,raw)
        analysis=analyze_letter(extracted) if j['kind']=='inbox' else None
        _finish(app,j,(extracted,used,status,language,hashlib.sha256(raw).hexdigest(),analysis))
    except Exception as exc:
        try: app.log_app_exception('/ocr/worker',exc)
        except Exception as log_error: report_failure('ocr.job_log',log_error)
        _finish(app,j,error=exc)
    return True


def _loop(app):
    global _WORKER
    try:
        needs_recovery=True
        while not _STOP.is_set():
            if needs_recovery:
                try:
                    with data_guard(),app.db() as con: recover_jobs(con)
                except Exception as exc:
                    report_failure('ocr.recover_jobs',exc)
                    if _STOP.wait(2): break
                    continue
                needs_recovery=False
            try:
                if one_job(app): continue
            except Exception as exc:
                needs_recovery=True
                try:app.log_app_exception('/ocr/scheduler',exc)
                except Exception as log_error: report_failure('ocr.scheduler_log',log_error)
                if _STOP.wait(2):break
                continue
            _WAKE.wait(10);_WAKE.clear()
    finally:
        with _LOCK:
            _WORKER=None


def start_worker(app):
    global _WORKER
    if not getattr(app,'INBOX_ASYNC_MODE',False):
        return
    with _LOCK:
        if _WORKER is None or not _WORKER.is_alive():
            _STOP.clear()
            _WORKER=threading.Thread(target=_loop,args=(app,),name='rk-ocr',daemon=True)
            _WORKER.start()
        _WAKE.set()


def stop_worker(timeout=3):
    deadline=time.monotonic()+max(0,timeout)
    with _LOCK:
        worker=_WORKER
        _STOP.set();_WAKE.set()
    lock=data_guard()
    if not lock.acquire(timeout=max(0,deadline-time.monotonic())):return False
    lock.release()
    if worker is not None and worker is not threading.current_thread():
        worker.join(max(0,deadline-time.monotonic()))
    return worker is None or not worker.is_alive()


def retry_job(app,inbox_id):
    with data_guard(),app.db() as con:
        row=con.execute('''SELECT i.id FROM inbox_items i JOIN inbox_analysis_jobs j ON j.inbox_id=i.id
            WHERE i.id=? AND i.status='pending' AND j.state='error' ''',(inbox_id,)).fetchone()
        if not row:return False
        queue_job(con,inbox_id)
    start_worker(app)
    return True
