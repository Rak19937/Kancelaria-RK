"""HTTP adapter for backups; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from rk_core.helpers import esc
from rk_core.failure_diagnostics import report_failure
from rk_core.memory_backup import sqlite_snapshot_bytes
from rk_core.backup_policy import backup_ok
from rk_core.data_guard import data_guard
from urllib.parse import quote
import io
import json
import os
import sqlite3
import tempfile
import uuid
import zipfile

class BackupsHTTPMixin:
    rk_required_services = ('APP_MODE', 'BACKUPS_DIR', 'CLOSE_BACKUPS_DIR', 'CloudCryptoError', 'DAILY_BACKUPS_DIR', 'DATA_DIR', 'DB_PATH', 'LOCAL_MODE', 'PENDING_RESTORE_MARKER', 'RECOVERY_DIR', 'VAULT_MAGIC', '_allowed_backup_by_token', '_database_summary', '_sqlite_backup', 'atomic_write_bytes', 'backup_secret', 'backup_secret_for_write', 'cloud_config', 'create_data_snapshot_zip', 'create_shutdown_backup', 'current_request_user', 'db', 'decode_full_snapshot', 'decrypt_cloud_snapshot', 'decrypt_vault', 'encrypt_cloud_snapshot', 'encrypt_vault', 'encrypted_blob', 'ensure_daily_backup', 'full_sqlite_integrity', 'immutable_audit', 'init_db', 'installed_import_source', 'layout', 'log_event', 'schedule_backup_restore', 'schedule_data_snapshot_restore', 'schedule_installed_import', 'settings_set', 'sqlite_integrity', 'validate_cloud_url', 'verify_snapshot_manifest')

    def backups_page(self,message=''):
        APP_MODE = self.rk_runtime.APP_MODE
        BACKUPS_DIR = self.rk_runtime.BACKUPS_DIR
        CLOSE_BACKUPS_DIR = self.rk_runtime.CLOSE_BACKUPS_DIR
        DAILY_BACKUPS_DIR = self.rk_runtime.DAILY_BACKUPS_DIR
        DB_PATH = self.rk_runtime.DB_PATH
        PENDING_RESTORE_MARKER = self.rk_runtime.PENDING_RESTORE_MARKER
        _database_summary = self.rk_runtime._database_summary
        current_request_user = self.rk_runtime.current_request_user
        ensure_daily_backup = self.rk_runtime.ensure_daily_backup
        installed_import_source = self.rk_runtime.installed_import_source
        layout = self.rk_runtime.layout
        sqlite_integrity = self.rk_runtime.sqlite_integrity
        when,path=ensure_daily_backup(prune=False); groups=[('Dzienne',DAILY_BACKUPS_DIR),('Przy zamykaniu',CLOSE_BACKUPS_DIR),('Przed aktualizacją',BACKUPS_DIR)]; rows=[]
        for label,folder in groups:
            folder.mkdir(parents=True,exist_ok=True)
            files=sorted(list(folder.glob('*.sqlite3'))+list(folder.glob('*.sqlite3.rkenc')),key=lambda x:x.stat().st_mtime,reverse=True)[:30]
            for x in files:
                restore=(f"<form method='post' action='/backups/restore' style='display:inline' onsubmit=\"return confirm('Przygotować przywrócenie tej kopii? Bieżąca baza zostanie wcześniej zabezpieczona, a właściwe przywrócenie nastąpi po ponownym uruchomieniu.');\"><input type='hidden' name='backup' value='{esc(x.name)}'><input type='password' name='passphrase' placeholder='Hasło starszej kopii (opcjonalnie)' autocomplete='off'><button class='btn small'>Przywróć</button></form>" if current_request_user() and current_request_user()['role']=='admin' else '')
                rows.append(f"<tr><td>{esc(label)}</td><td>{esc(datetime.fromtimestamp(x.stat().st_mtime).strftime('%d.%m.%Y %H:%M'))}</td><td>{esc(x.name)}{' 🔒' if x.name.endswith('.rkenc') else ''}</td><td>{x.stat().st_size/1024:.1f} KB</td><td>{restore}</td></tr>")
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        pending=''
        if PENDING_RESTORE_MARKER.exists():
            try: pmeta=json.loads(PENDING_RESTORE_MARKER.read_text(encoding='utf-8'))
            except Exception: pmeta={}
            if pmeta.get('kind')=='installed_import':
                pending="<div class='notice'><b>Import danych Installed jest przygotowany.</b> Zamknij RK KANCELARIA i uruchom ją ponownie. Baza i dokumenty zostaną przełączone dopiero przy starcie, po wykonaniu kopii bezpieczeństwa.</div>"
            else:
                pending="<div class='notice'><b>Przywrócenie jest zaplanowane.</b> Zamknij RK KANCELARIA i uruchom ją ponownie. Przed podmianą zostanie zachowana dodatkowa kopia bieżącej bazy.</div>"

        db_ok,db_reason=sqlite_integrity(DB_PATH)
        db_state=(f"<span class='backup-ok'>✓ Baza SQLite: {esc(db_reason)}</span>" if db_ok else f"<span class='conflict-warning'>⚠ Baza SQLite: {esc(db_reason)}</span>")
        import_card=''
        src=installed_import_source()
        if src:
            src_dir,src_db=src; ss=_database_summary(src_db); ds=_database_summary(DB_PATH) if DB_PATH.exists() else {'core_records':0,'latest_activity':'','version':''}
            counts=ss.get('counts',{})
            summary=(f"{counts.get('cases',0)} spraw · {counts.get('documents',0)} dokumentów · {counts.get('tasks',0)} zadań")
            admin=bool(current_request_user() and current_request_user()['role']=='admin')
            button=("<form method='post' action='/data/import-installed' onsubmit=\"return confirm('Przygotować import danych ze starej wersji Installed? Bieżąca baza i dokumenty zostaną wcześniej skopiowane do backup_przed_importem. Właściwa podmiana nastąpi dopiero po restarcie.');\"><button class='btn primary'>Importuj dane z Installed</button></form>" if admin and not PENDING_RESTORE_MARKER.exists() else '')
            import_card=f"""<div class='card'><div class='section-head'><div><h2>Import ze starej RK KANCELARIA (Installed)</h2><div class='small muted'>Program wykrył osobny katalog danych: {esc(str(src_dir))}</div></div></div><p><b>Źródło:</b> {esc(summary)}<br><b>Wersja źródła:</b> {esc(ss.get('version') or 'nieoznaczona')}<br><b>Ostatnia aktywność:</b> {esc(ss.get('latest_activity') or 'brak danych')}<br><b>Bieżąca baza:</b> {int(ds.get('core_records') or 0)} elementów roboczych · ostatnia aktywność {esc(ds.get('latest_activity') or '—')}</p><p class='small muted'>Import jest chroniony: źródło przechodzi quick_check, przed importem powstaje kopia bazy, dokumentów i projektów pism, a program blokuje automatyczne nadpisanie bazy zawierającej nowszą aktywność.</p>{button}</div><br>"""
        elif APP_MODE=='portable':
            import_card="<div class='card'><h2>Import ze starej wersji</h2><div class='small muted'>Nie znaleziono osobnej bazy Installed w standardowym katalogu %LOCALAPPDATA%\\RK_KANCELARIA\\Dane.</div></div><br>"

        body=f"""<div class='topbar'><div><h1>Kopie bezpieczeństwa</h1><div class='sub'>Kopie dzienne + kopie przy zamykaniu. Przywracanie i import są wykonywane bezpiecznie po restarcie.</div></div><div><a class='btn' href='/recovery'>Recovery</a> <a class='btn' href='/security'>Szyfrowanie</a> <a class='btn primary' href='/backup/snapshot'>Pełny snapshot</a></div></div>{msg}{pending}<div class='notice'><b>Ostatnia automatyczna kopia dzienna:</b> {esc(when)}<br><span class='small'>{esc(path)}</span><br>{db_state}</div>{import_card}<div class='card'><table><tr><th>Rodzaj</th><th>Data</th><th>Plik</th><th>Rozmiar</th><th></th></tr>{''.join(rows) or '<tr><td colspan=5>Brak kopii.</td></tr>'}</table></div>"""
        self.send_html(layout('Kopie bezpieczeństwa',body,'backups'))


    def data_import_installed(self,f):
        log_event = self.rk_runtime.log_event
        schedule_installed_import = self.rk_runtime.schedule_installed_import
        if not self.require_admin(): return
        ok,msg=schedule_installed_import()
        if ok:
            log_event('Użytkownik przygotował import danych z wersji Installed','WARNING')
        return self.backups_page(msg)


    def backup_restore_schedule(self,f):
        _allowed_backup_by_token = self.rk_runtime._allowed_backup_by_token
        create_shutdown_backup = self.rk_runtime.create_shutdown_backup
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        schedule_backup_restore = self.rk_runtime.schedule_backup_restore
        if not self.require_admin(): return
        # The same reentrant lock covers lookup, safety copy and authenticated
        # staging. No other RK backup can prune the selected source in between.
        with data_guard():
            p=_allowed_backup_by_token(f.get('backup',''))
            if not p:
                ok,msg=False,'Nie znaleziono wskazanej kopii lub ścieżka jest niedozwolona.'
            else:
                result=create_shutdown_backup(retention=30,prune=False)
                if not backup_ok(result):
                    ok,msg=False,'Nie wykonano kopii bezpieczeństwa. Przywracanie wstrzymane. Ustaw klucz lub sprawdź dziennik.'
                else:
                    ok,msg=schedule_backup_restore(p,f.get('passphrase',''))
        if ok:
            try:
                with db() as con: immutable_audit(con,None,'backup',None,'Zaplanowano przywrócenie backupu',p.name,self.current_author(f))
            except Exception as exc:
                report_failure('backup.restore',exc)
                msg+=' UWAGA: operacja została zaplanowana, ale zapis audytu nie powiódł się.'
        return self.backups_page(msg)


    def recovery_page(self,message=''):
        BACKUPS_DIR = self.rk_runtime.BACKUPS_DIR
        CLOSE_BACKUPS_DIR = self.rk_runtime.CLOSE_BACKUPS_DIR
        DAILY_BACKUPS_DIR = self.rk_runtime.DAILY_BACKUPS_DIR
        DB_PATH = self.rk_runtime.DB_PATH
        RECOVERY_DIR = self.rk_runtime.RECOVERY_DIR
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        sqlite_integrity = self.rk_runtime.sqlite_integrity
        if not self.require_admin(): return
        quick_ok,quick_reason=sqlite_integrity(DB_PATH)
        with db() as con:
            last=con.execute("SELECT * FROM system_checks WHERE check_type='integrity' ORDER BY id DESC LIMIT 1").fetchone()
        backups=sum(1 for folder in (DAILY_BACKUPS_DIR,CLOSE_BACKUPS_DIR,BACKUPS_DIR) for _ in folder.glob('*.sqlite3*'))
        last_html=(f"<b>Ostatnia pełna kontrola:</b> {esc(last['created_at'])} · {esc(last['result'])}<br><span class='small'>{esc(last['details'])}</span>" if last else "Pełna kontrola integralności nie była jeszcze uruchamiana.")
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        state=(f"<span class='backup-ok'>✓ quick_check: {esc(quick_reason)}</span>" if quick_ok else f"<span class='conflict-warning'>⚠ quick_check: {esc(quick_reason)}</span>")
        body=f"""<div class='topbar'><div><h1>Recovery i integralność</h1><div class='sub'>Kontrola bazy, ręczne kopie i pełny przenośny snapshot danych.</div></div><a class='btn' href='/backups'>← Kopie bezpieczeństwa</a></div>{msg}
        <div class='grid'><div class='card span6'><h2>Stan bazy</h2><p>{state}</p><p>{last_html}</p><form method='post' action='/recovery/check'><button class='btn primary'>Uruchom pełny integrity_check</button></form><p class='small muted'>Pełny test jest dokładniejszy niż codzienny quick_check i może potrwać dłużej przy dużej bazie.</p></div>
        <div class='card span6'><h2>Kopia ratunkowa</h2><p><b>Znalezione kopie:</b> {backups}</p><form method='post' action='/backup/manual' style='margin-bottom:8px'><button class='btn'>Wykonaj backup teraz</button></form><form method='post' action='/recovery/test-restore' style='display:inline'><button class='btn'>Przetestuj odtworzenie</button></form> <a class='btn primary' href='/backup/snapshot'>Pobierz pełny snapshot</a><p class='small muted'>Test tworzy pełny snapshot, odtwarza jego bazę w pamięci i sprawdza obecność wszystkich plików dokumentów. Nie zmienia bieżących danych.</p><hr><form method='post' enctype='multipart/form-data' action='/recovery/snapshot-import' onsubmit="return confirm('Przygotować przywrócenie pełnego snapshotu? Bieżący stan zostanie zabezpieczony, a przełączenie nastąpi po restarcie.');"><label>Przywróć pełny snapshot</label><p class='small muted'>Import w przeglądarce: całe żądanie maks. 64 MiB (razem z formularzem). Dla pliku od 63 MiB wybierz odzyskiwanie offline: zamknij wszystkie instancje RK KANCELARIA, uruchom ODZYSKAJ_DANE.bat obok EXE i wskaż pełny snapshot. W trybie ze źródeł: python desktop.py --recover-snapshot. Wymagane jest wolne miejsce, a dla kopii szyfrowanej również hasło.</p><input type='file' name='snapshot' accept='.zip,.rkenc' required><label>Hasło (tylko dla pliku .rkenc)</label><input type='password' name='passphrase' autocomplete='off'><label><input type='checkbox' name='allow_plaintext' value='1'> Potwierdzam zaufane pochodzenie jawnego ZIP</label><button class='btn'>Zweryfikuj i przygotuj restore</button></form></div></div>
        <br><div class='card'><h2>Tryb ratunkowy</h2><p>Przy starcie RK KANCELARIA sprawdza bazę i zachowuje kopie przed operacjami przywracania/importu. Uszkodzonego pliku nie nadpisujemy „w ciemno”. Przywrócenie backupu jest planowane i wykonywane dopiero po restarcie programu.</p><p><b>Katalog Recovery:</b><br><code>{esc(str(RECOVERY_DIR))}</code></p></div>"""
        self.send_html(layout('Recovery',body,'recovery'))


    def recovery_check(self,f):
        DB_PATH = self.rk_runtime.DB_PATH
        db = self.rk_runtime.db
        full_sqlite_integrity = self.rk_runtime.full_sqlite_integrity
        immutable_audit = self.rk_runtime.immutable_audit
        if not self.require_admin(): return
        ok,details=full_sqlite_integrity(DB_PATH); result='OK' if ok else 'BŁĄD'
        with db() as con:
            con.execute("INSERT INTO system_checks(check_type,result,details,created_by) VALUES('integrity',?,?,?)",(result,details,self.current_author(f)))
            immutable_audit(con,None,'system_check',None,'Pełna kontrola integralności SQLite',f'{result}: {details}',self.current_author(f))
        return self.recovery_page(f'Pełna kontrola zakończona: {result} — {details}')


    def recovery_test_restore(self,f):
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        create_data_snapshot_zip = self.rk_runtime.create_data_snapshot_zip
        db = self.rk_runtime.db
        full_sqlite_integrity = self.rk_runtime.full_sqlite_integrity
        immutable_audit = self.rk_runtime.immutable_audit
        verify_snapshot_manifest = self.rk_runtime.verify_snapshot_manifest
        if not self.require_admin(): return
        author=self.current_author(f)
        try:
            raw,name=create_data_snapshot_zip()
            with zipfile.ZipFile(io.BytesIO(raw),'r') as z:
                names=set(z.namelist())
                manifest=json.loads(z.read('snapshot.json').decode('utf-8'))
                checked=verify_snapshot_manifest(z,manifest,allow_legacy=True)
                from rk_core.memory_backup import MAX_DATABASE_BYTES
                if z.getinfo('sprawnik.sqlite3').file_size>MAX_DATABASE_BYTES:raise RuntimeError('Baza przekracza limit testu w pamięci')
                test_con=sqlite3.connect(':memory:'); test_con.row_factory=sqlite3.Row
                try:
                    test_con.deserialize(z.read('sprawnik.sqlite3'))
                    test_con.execute('PRAGMA trusted_schema=OFF')
                    if [tuple(r) for r in test_con.execute('PRAGMA integrity_check')]!=[('ok',)]:raise RuntimeError('Naruszona integralność bazy')
                    counts={t:int(test_con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]) for t in ('cases','documents','tasks','case_assertions','case_claims')}
                    missing=[]
                    for d in test_con.execute("SELECT case_id,stored_name FROM documents WHERE stored_name<>''"):
                        expected=f"dokumenty/sprawa_{d['case_id']}/{d['stored_name']}"
                        if expected not in names: missing.append(expected)
                    for v in test_con.execute('SELECT stored_name FROM dev3_vault_files'):
                        expected='dokumenty/_vault/'+v[0]
                        if expected not in names:missing.append(expected)
                finally:
                    test_con.close()
                if missing: raise RuntimeError(f'brakuje {len(missing)} plików dokumentów; pierwszy: {missing[0]}')
                details=' · '.join(f'{k}: {v}' for k,v in counts.items())+f' · pliki dokumentów: komplet · SHA-256: {checked} plików · {name}'
                result='OK'
        except Exception as exc:
            result='BŁĄD'; details=str(exc)
        with db() as con:
            con.execute("INSERT INTO system_checks(check_type,result,details,created_by) VALUES('restore_test',?,?,?)",(result,details,author))
            immutable_audit(con,None,'system_check',None,'Test odtworzenia pełnego snapshotu',f'{result}: {details}',author)
        return self.recovery_page(f'Test odtworzenia: {result} — {details}')


    def manual_backup_now(self,f):
        create_shutdown_backup = self.rk_runtime.create_shutdown_backup
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        if not self.require_admin(): return
        when,path=create_shutdown_backup(retention=30)
        if not backup_ok((when,path)):return self.recovery_page('Nie wykonano backupu. Ustaw klucz lub sprawdź dziennik.')
        try:
            with db() as con: immutable_audit(con,None,'backup',None,'Wykonano ręczny backup',str(path),self.current_author(f))
        except Exception as exc:
            report_failure('backup.manual',exc)
            return self.recovery_page(f'Backup wykonany: {when} · {path} — UWAGA: zapis audytu nie powiódł się.')
        return self.recovery_page(f'Backup wykonany: {when} · {path}')


    def full_snapshot_download(self):
        layout = self.rk_runtime.layout
        if not self.require_admin(): return
        body='''<div class="topbar"><h1>Zaszyfruj pełny snapshot</h1><a class="btn" href="/backups">Wróć</a></div>
        <div class="card"><p>Pełna kopia zawiera bazę kancelarii i wszystkie załączniki.
        Wybierz silne hasło (minimum 12 znaków); nie jest ono zapisywane przez aplikację. Kopie od 63 MiB przywracaj offline przez ODZYSKAJ_DANE.bat, po zamknięciu programu.
        Bez hasła odzyskanie danych z kopii będzie niemożliwe.</p>
        <form method="post" action="/backup/snapshot/download">
        <label>Hasło kopii</label><input type="password" name="passphrase" minlength="12" autocomplete="new-password" required>
        <label>Powtórz hasło</label><input type="password" name="passphrase_confirm" minlength="12" autocomplete="new-password" required>
        <button class="btn primary">Pobierz zaszyfrowany snapshot</button></form></div>'''
        self.send_html(layout('Pełny snapshot',body,'backups'))


    def full_snapshot_download_encrypted(self,f):
        create_data_snapshot_zip = self.rk_runtime.create_data_snapshot_zip
        db = self.rk_runtime.db
        encrypt_vault = self.rk_runtime.encrypt_vault
        immutable_audit = self.rk_runtime.immutable_audit
        layout = self.rk_runtime.layout
        if not self.require_admin(): return
        password=f.get('passphrase','') or ''
        if len(password)<12 or password!=f.get('passphrase_confirm',''):
            return self.send_html(layout('Błąd hasła','<div class="card">Hasło musi mieć co najmniej 12 znaków, a oba pola muszą być identyczne.</div>','backups'),400)
        raw,name=create_data_snapshot_zip()
        data=encrypt_vault(raw,password)
        secure_name=name+'.rkenc'
        with db() as con:
            immutable_audit(con,None,'snapshot',None,'Pobrano zaszyfrowany snapshot',secure_name,self.current_author())
        self.send_response(200)
        self.send_header('Content-Type','application/octet-stream')
        self.send_header('Content-Disposition',f"attachment; filename*=UTF-8''{quote(secure_name)}")
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers();self.wfile.write(data)


    def full_snapshot_import(self,f,files):
        VAULT_MAGIC = self.rk_runtime.VAULT_MAGIC
        create_shutdown_backup = self.rk_runtime.create_shutdown_backup
        db = self.rk_runtime.db
        decrypt_vault = self.rk_runtime.decrypt_vault
        immutable_audit = self.rk_runtime.immutable_audit
        schedule_data_snapshot_restore = self.rk_runtime.schedule_data_snapshot_restore
        if not self.require_admin(): return
        uploaded=files.get('snapshot')
        if not uploaded or not uploaded[1]: return self.recovery_page('Wybierz plik snapshot ZIP lub RKENC.')
        try:raw=self.rk_runtime.decode_full_snapshot(uploaded[1],f.get('passphrase',''),allow_plaintext=f.get('allow_plaintext')=='1')
        except (ValueError,RuntimeError):return self.recovery_page('Nie uwierzytelniono kopii albo nie potwierdzono zaufanego pochodzenia ZIP.')
        result=create_shutdown_backup(retention=30)
        if not backup_ok(result):return self.recovery_page('Nie wykonano kopii bezpieczeństwa. Przywracanie wstrzymane.')
        ok,msg=schedule_data_snapshot_restore(raw,uploaded[0] or 'snapshot',0)
        if ok:
            try:
                with db() as con: immutable_audit(con,None,'snapshot',None,'Zaplanowano przywrócenie pełnego snapshotu',uploaded[0] or 'snapshot',self.current_author(f))
            except Exception as exc:
                report_failure('backup.snapshot_restore',exc)
                msg+=' UWAGA: operacja została zaplanowana, ale zapis audytu nie powiódł się.'
        return self.recovery_page(msg)


    def cloud_page(self,message=''):
        PENDING_RESTORE_MARKER = self.rk_runtime.PENDING_RESTORE_MARKER
        cloud_config = self.rk_runtime.cloud_config
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        if not self.require_admin(): return
        with db() as con: cfg=cloud_config(con)
        remote='Nie sprawdzano serwera.'; remote_class='small muted'
        if cfg['url'] and cfg['token']:
            try:
                from rk_cloud import get_meta
                m=get_meta(cfg['url'],cfg['office_id'],cfg['token'])
                remote=(f"Serwer: v{m.version} · {m.size/1024/1024:.1f} MB · {m.updated_at or '—'}" if m.exists else 'Serwer nie ma jeszcze snapshotu tej kancelarii.')
                remote_class='backup-ok'
            except Exception as exc:
                remote=f'Nie udało się odczytać serwera: {exc}'; remote_class='conflict-warning'
        token_hint=('••••••••'+cfg['token'][-4:] if cfg['token'] else 'nie ustawiono')
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        pending=''
        if PENDING_RESTORE_MARKER.exists():
            try: pm=json.loads(PENDING_RESTORE_MARKER.read_text(encoding='utf-8'))
            except Exception: pm={}
            if pm.get('kind')=='cloud_snapshot': pending="<div class='notice'><b>Pobranie z Cloud jest przygotowane.</b> Zamknij i ponownie uruchom RK KANCELARIA, aby bezpiecznie przełączyć bazę i pliki.</div>"
        body=f"""<div class='topbar'><div><h1>Cloud i urządzenia</h1><div class='sub'>Wersjonowana synchronizacja pełnego stanu + fundament pracy Windows / telefon / tablet.</div></div><a class='btn' href='/recovery'>Recovery</a></div>{msg}{pending}
        <div class='grid'><div class='card span6'><h2>Konfiguracja Cloud Bridge</h2><form method='post' action='/cloud/config'><label>Adres HTTPS serwera</label><input name='url' value='{esc(cfg['url'])}' placeholder='https://cloud.twojakancelaria.pl'><label>ID kancelarii</label><input name='office_id' value='{esc(cfg['office_id'])}' required><label>Token dostępu</label><input type='password' name='token' placeholder='{esc(token_hint)}'><div class='small muted'>Pozostaw token pusty, aby zachować obecny. W produkcji używaj HTTPS/VPN; nie wystawiaj lokalnego HTTP do Internetu.</div><button class='btn primary'>Zapisz konfigurację</button></form></div>
        <div class='card span6'><h2>Stan synchronizacji</h2><p><b>Lokalnie zapamiętana wersja:</b> v{esc(cfg['last_version'])}<br><b>Ostatnia synchronizacja:</b> {esc(cfg['last_sync'] or '—')}</p><p class='{remote_class}'>{esc(remote)}</p><div class='case-control-bar'><form method='post' action='/cloud/check'><button class='btn'>Sprawdź połączenie</button></form><form method='post' action='/cloud/push' onsubmit="return confirm('Wysłać pełny aktualny snapshot do Cloud? Wersja serwera musi zgadzać się z wersją ostatnio widzianą przez ten komputer.');"><label>Hasło szyfrowania Cloud (minimum 12 znaków; nie jest zapisywane)</label><input type='password' name='cloud_passphrase' minlength='12' required autocomplete='off'><button class='btn primary'>Wyślij do Cloud</button></form></div><br><form method='post' action='/cloud/pull' onsubmit="return confirm('Pobrać stan z Cloud? Bieżący lokalny stan zostanie najpierw zabezpieczony, a podmiana nastąpi dopiero po ponownym uruchomieniu.');"><label>Hasło odszyfrowania Cloud</label><input type='password' name='cloud_passphrase' minlength='12' required autocomplete='off'><button class='btn'>Pobierz z Cloud</button></form></div></div>
        <br><div class='card'><h2>Telefon / tablet / PWA</h2><p>DEV8 jest przygotowany jako PWA: po wystawieniu tej samej aplikacji przez bezpieczny HTTPS możesz dodać RK KANCELARIA do ekranu głównego telefonu/tabletu. Service Worker buforuje wyłącznie statyczny interfejs — dane spraw i dokumenty nie są utrwalane offline w pamięci przeglądarki.</p><p class='small muted'>Cloud Bridge używa PostgreSQL jako magazynu wersjonowanych snapshotów z kontrolą konfliktu. Nie udaje scalania rekord-po-rekordzie: jeśli dwa urządzenia zmienią dane niezależnie, program blokuje ciche nadpisanie i wymaga świadomego rozstrzygnięcia.</p></div>"""
        self.send_html(layout('Cloud',body,'cloud'))


    def cloud_config_update(self,f):
        CloudCryptoError = self.rk_runtime.CloudCryptoError
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        settings_set = self.rk_runtime.settings_set
        validate_cloud_url = self.rk_runtime.validate_cloud_url
        if not self.require_admin(): return
        url=(f.get('url','') or '').strip().rstrip('/')
        office=(f.get('office_id','') or 'default').strip()[:180]
        token=(f.get('token','') or '').strip()
        if url:
            try:validate_cloud_url(url)
            except CloudCryptoError as exc:return self.cloud_page(str(exc))
        with db() as con:
            settings_set(con,'cloud_url',url); settings_set(con,'cloud_office_id',office)
            if token: settings_set(con,'cloud_token',token)
            immutable_audit(con,None,'cloud',None,'Zmieniono konfigurację Cloud',f'URL: {url or "—"}\nKancelaria: {office}',self.current_author(f))
        return self.cloud_page('Konfiguracja Cloud została zapisana.')


    def cloud_check(self,f):
        cloud_config = self.rk_runtime.cloud_config
        db = self.rk_runtime.db
        if not self.require_admin(): return
        with db() as con: cfg=cloud_config(con)
        try:
            from rk_cloud import health,get_meta
            h=health(cfg['url'],cfg['token']); m=get_meta(cfg['url'],cfg['office_id'],cfg['token'])
            text=f"Połączenie działa. {h.get('service','RK Cloud')} · zdalna wersja v{m.version if m.exists else 0}."
        except Exception as exc: text=f'Błąd połączenia: {exc}'
        return self.cloud_page(text)


    def cloud_push(self,f):
        LOCAL_MODE = self.rk_runtime.LOCAL_MODE
        cloud_config = self.rk_runtime.cloud_config
        create_data_snapshot_zip = self.rk_runtime.create_data_snapshot_zip
        db = self.rk_runtime.db
        encrypt_cloud_snapshot = self.rk_runtime.encrypt_cloud_snapshot
        immutable_audit = self.rk_runtime.immutable_audit
        settings_set = self.rk_runtime.settings_set
        validate_cloud_url = self.rk_runtime.validate_cloud_url
        if not self.require_admin():return
        if not LOCAL_MODE and os.getenv('RK_HTTPS_PROXY','0').lower() not in ('1','true','yes'):
            return self.cloud_page('Cloud wymaga bezpiecznego HTTPS dla dostępu przez LAN.')
        passphrase=str(f.get('cloud_passphrase') or '')
        if len(passphrase)<12:return self.cloud_page('Podaj hasło szyfrowania Cloud (minimum 12 znaków).')
        with db() as con:cfg=cloud_config(con)
        try:
            from rk_cloud import get_meta,push_snapshot
            validate_cloud_url(cfg['url'])
            remote=get_meta(cfg['url'],cfg['office_id'],cfg['token'])
            remembered=int(cfg['last_version'] or 0)
            if remote.version!=remembered:
                return self.cloud_page(f'Konflikt Cloud: serwer ma v{remote.version}, a komputer v{remembered}. Nie wysłano danych.')
            raw,name=create_data_snapshot_zip()
            encrypted=encrypt_cloud_snapshot(raw,passphrase)
            result=push_snapshot(cfg['url'],cfg['office_id'],cfg['token'],encrypted,remote.version)
            with db() as con:
                settings_set(con,'cloud_last_version',str(result.version))
                settings_set(con,'cloud_last_sync',datetime.now().isoformat(timespec='seconds'))
                settings_set(con,'cloud_last_sha256',result.sha256)
                immutable_audit(con,None,'cloud',None,'Wysłano zaszyfrowany snapshot Cloud',
                    f'{name}; wersja {result.version}; SHA-256 {result.sha256}',self.current_author(f))
            return self.cloud_page(f'Zaszyfrowany snapshot przesłano do Cloud (v{result.version}). Zapamiętaj hasło!')
        except Exception as exc:return self.cloud_page('Nie wysłano danych: '+str(exc))


    def cloud_pull(self,f):
        LOCAL_MODE = self.rk_runtime.LOCAL_MODE
        cloud_config = self.rk_runtime.cloud_config
        create_shutdown_backup = self.rk_runtime.create_shutdown_backup
        db = self.rk_runtime.db
        decrypt_cloud_snapshot = self.rk_runtime.decrypt_cloud_snapshot
        immutable_audit = self.rk_runtime.immutable_audit
        schedule_data_snapshot_restore = self.rk_runtime.schedule_data_snapshot_restore
        validate_cloud_url = self.rk_runtime.validate_cloud_url
        if not self.require_admin():return
        if not LOCAL_MODE and os.getenv('RK_HTTPS_PROXY','0').lower() not in ('1','true','yes'):
            return self.cloud_page('Cloud wymaga bezpiecznego HTTPS dla dostępu przez LAN.')
        passphrase=str(f.get('cloud_passphrase') or '')
        if len(passphrase)<12:return self.cloud_page('Podaj hasło odszyfrowania Cloud.')
        with db() as con:cfg=cloud_config(con)
        try:
            from rk_cloud import pull_snapshot
            validate_cloud_url(cfg['url'])
            raw,meta=pull_snapshot(cfg['url'],cfg['office_id'],cfg['token'])
            plaintext=decrypt_cloud_snapshot(raw,passphrase) # authenticate before any DB modification
            result=create_shutdown_backup(retention=30)
            if not backup_ok(result):return self.cloud_page('Nie wykonano kopii bezpieczeństwa. Przywracanie Cloud wstrzymane.')
            ok,msg=schedule_data_snapshot_restore(plaintext,f"Cloud {cfg['office_id']}",meta.version)
            if ok:
                try:
                    with db() as con:immutable_audit(con,None,'cloud',None,
                        'Zaplanowano przywrócenie zaszyfrowanego Cloud',f'Wersja: {meta.version}',self.current_author(f))
                except Exception as exc:
                    report_failure('cloud.restore_audit',exc)
                    msg+=' UWAGA: operacja została zaplanowana, ale zapis audytu nie powiódł się.'
            return self.cloud_page(msg)
        except Exception as exc:return self.cloud_page('Nie pobrano danych: '+str(exc))


    def encrypted_backup(self,f):
        DATA_DIR = self.rk_runtime.DATA_DIR
        DB_PATH = self.rk_runtime.DB_PATH
        _sqlite_backup = self.rk_runtime._sqlite_backup
        backup_secret = self.rk_runtime.backup_secret
        db = self.rk_runtime.db
        encrypted_blob = self.rk_runtime.encrypted_blob
        immutable_audit = self.rk_runtime.immutable_audit
        if not self.require_admin(): return
        try:
            with db() as con: secret=self.rk_runtime.backup_secret_for_write(con)
        except Exception as exc:
            report_failure('backup.download_key',exc)
            return self.security_page('Najpierw ustaw dostępny klucz szyfrowania backupów.')
        # No plaintext staging file on disk, including on encryption failure.
        raw=sqlite_snapshot_bytes(DB_PATH)
        data=encrypted_blob(raw,secret); name=f"rk_kancelaria_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite3.rkenc"
        with db() as con: immutable_audit(con,None,'backup',None,'Pobrano zaszyfrowany backup',name,self.current_author(f))
        self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Disposition',f'attachment; filename="{name}"'); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)


    def backup(self):
        DB_PATH = self.rk_runtime.DB_PATH
        _sqlite_backup = self.rk_runtime._sqlite_backup
        init_db = self.rk_runtime.init_db
        if not self.require_admin(): return
        if not DB_PATH.exists(): init_db()
        # Nie czytamy samego pliku .sqlite3, bo aktywne dane mogą być jeszcze w WAL.
        # SQLite backup API tworzy spójną migawkę.
        data=sqlite_snapshot_bytes(DB_PATH)
        name=f"rk_kancelaria_backup_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.sqlite3"
        self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Disposition',f'attachment; filename="{name}"'); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)

