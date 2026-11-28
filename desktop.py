# -*- coding: utf-8 -*-
"""RK KANCELARIA 0.2.0-dev3 — natywne okno Desktop na Qt WebEngine.

Frontend HTML/CSS/JS i backend Python/SQLite pozostają bez zmian architektonicznych.
Qt zapewnia własne okno aplikacji; nie uruchamia Edge/Chrome jako zwykłej przeglądarki.
"""
from __future__ import annotations

import os
import sys
import sqlite3
import shutil
import uuid
import threading
import time
import traceback
from pathlib import Path
from urllib.request import urlopen

from rk_paths import resolve_runtime_paths, installed_data_dir
from rk_core.failure_diagnostics import report_failure

# Desktop zawsze działa na lokalnym backendzie i we własnym oknie Qt.
os.environ['SPRAWNIK_OPEN_BROWSER'] = '0'
os.environ['SPRAWNIK_AUTO_SHUTDOWN'] = '0'
os.environ['SPRAWNIK_HOST'] = '127.0.0.1'
os.environ['RK_KANCELARIA_DESKTOP'] = '1'
os.environ['RK_KANCELARIA_DESKTOP_ENGINE'] = 'qtwebengine'

# Domyślnie korzystamy z akceleracji GPU. Awaryjny launcher --safe-gpu
# wyłącza ją tylko na komputerach ze sterownikiem sprawiającym problemy.
if '--safe-gpu' in sys.argv:
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--disable-gpu --disable-extensions --disable-background-networking'
else:
    os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-extensions --disable-background-networking')

# Self-test 0.2 NIGDY nie dotyka właściwej bazy użytkownika.
# Nie korzystamy z systemowego TEMP/TMP (na Windows może być ustawiony na
# nieistniejący katalog i powodować WinError 267). Test tworzy własny,
# jednoznaczny katalog pod LOCALAPPDATA/RK_KANCELARIA/Testy.
_SELFTEST_DIR = None
if '--self-test' in sys.argv or '--self-test-recovery' in sys.argv:
    _root = Path(os.getenv('LOCALAPPDATA') or os.getenv('APPDATA') or str(Path.home())) / 'RK_KANCELARIA' / 'Testy'
    _root.mkdir(parents=True, exist_ok=True)
    _SELFTEST_DIR = _root / ('selftest_' + uuid.uuid4().hex)
    _SELFTEST_DIR.mkdir(parents=True, exist_ok=False)
    os.environ['SPRAWNIK_DATA_DIR'] = str(_SELFTEST_DIR)
    test_db = _SELFTEST_DIR / 'sprawnik.sqlite3'
    # sqlite3.Connection's context manager does NOT close the Windows handle.
    con = sqlite3.connect(test_db)
    try:
        con.execute('PRAGMA user_version=0')
        con.commit()
    finally:
        con.close()
    del con

# Synchronizacja Installed <-> Portable jest wykonywana wyłącznie, gdy istnieje
# para zapisana w .rk_sync_state.json albo gdy Portable widzi istniejącą bazę Installed.
# Dzięki temu podłączenie Portable do obcego komputera nie tworzy tam danych bez pytania.
def _early_message_box(title: str, text: str, error: bool = False) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root=tk.Tk(); root.withdraw()
        (messagebox.showerror if error else messagebox.showinfo)(title,text)
        root.destroy()
    except Exception as exc:
        report_failure('desktop.early_dialog',exc)


_PRE_RUNTIME = resolve_runtime_paths(__file__)
_AUTO_SYNC_FLAG = _PRE_RUNTIME.app_dir / 'auto_sync.flag'


def _sync_peer_for_runtime():
    if not _AUTO_SYNC_FLAG.is_file() or _PRE_RUNTIME.mode == 'custom':
        return None
    try:
        import rk_sync
        here = _PRE_RUNTIME.data_dir
        state = rk_sync.read_state(here)
        if _PRE_RUNTIME.mode == 'portable':
            peer = installed_data_dir()
            # Pierwsze automatyczne parowanie tylko z istniejącą instalacją.
            if not (peer / 'sprawnik.sqlite3').is_file() and not state.get('pair_id'):
                return None
            return peer
        peer_hint = str(state.get('peer_hint') or '').strip()
        if peer_hint:
            peer = Path(peer_hint).expanduser()
            if peer.exists():
                return peer.resolve()
    except Exception as exc:
        report_failure('desktop.peer_lookup',exc)
        return None
    return None


def _prestart_sync() -> bool:
    peer = _sync_peer_for_runtime()
    if peer is None:
        return True
    try:
        import rk_sync
        if _PRE_RUNTIME.mode == 'portable':
            inst, port = peer, _PRE_RUNTIME.data_dir
        else:
            inst, port = _PRE_RUNTIME.data_dir, peer
        rk_sync.sync(inst, port, 'auto')
        return True
    except Exception as exc:
        try:
            import rk_sync
            if isinstance(exc, rk_sync.SyncConflict):
                # Konflikt wymaga jawnego wyboru; synchronizator robi backup celu.
                rk_sync.run_gui(inst, port)
                return rk_sync.status(inst, port).get('same', False)
        except Exception as recovery_error:
            report_failure('desktop.prestart_sync',recovery_error)
        _early_message_box('RK KANCELARIA — synchronizacja',
                    'Nie można bezpiecznie zsynchronizować danych przed uruchomieniem.\n\n'
                    + str(exc) + '\n\nUruchom SYNCHRONIZUJ.bat albo zamknij drugą kopię programu.', True)
        return False


def _postclose_sync() -> None:
    peer = _sync_peer_for_runtime()
    if peer is None:
        return
    try:
        import rk_sync
        if _PRE_RUNTIME.mode == 'portable':
            inst, port = peer, _PRE_RUNTIME.data_dir
        else:
            inst, port = _PRE_RUNTIME.data_dir, peer
        result = rk_sync.sync(inst, port, 'auto')
        log('Synchronizacja po zamknięciu: ' + result.message)
    except Exception as exc:
        log('Synchronizacja po zamknięciu — wymaga ręcznej obsługi: ' + repr(exc))
        message_box('RK KANCELARIA — synchronizacja',
                    'Program został zamknięty, ale nie udało się automatycznie zsynchronizować danych.\n\n'
                    + str(exc) + '\n\nDane lokalne są zachowane. Uruchom SYNCHRONIZUJ.bat.', True)


# Pre-sync musi nastąpić przed importem app.py, zanim backend otworzy bazę.
import app  # noqa: E402

LOG_PATH = app.DATA_DIR / 'rk_kancelaria_desktop.log'


def log(message: str) -> None:
    try:
        app.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open('a', encoding='utf-8') as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception as exc:
        report_failure('desktop.log',exc)


def message_box(title: str, text: str, error: bool = False) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root=tk.Tk(); root.withdraw()
        (messagebox.showerror if error else messagebox.showinfo)(title,text)
        root.destroy()
    except Exception as exc:
        report_failure('desktop.message_box',exc)


def prepare_backend():
    app.prepare_runtime()
    # Usuń znacznik z poprzedniego uruchomienia. W trybie Qt jest on używany
    # przez przycisk „Zamknij program” na ekranie logowania.
    try: app.DESKTOP_EXIT_FLAG.unlink(missing_ok=True)
    except OSError: pass
    restore_msg=app.apply_pending_restore_if_any()
    recovery_msg=app.recover_database_if_needed()
    if restore_msg: log(restore_msg)
    if recovery_msg: log(recovery_msg)
    app.init_db(); app.purge_old_trash(); app.ensure_daily_backup()
    status,info=app.ensure_full_daily_backup(); log(f"Pełny backup: {status} — {info}")
    try: app.VERSION_MARKER.write_text(app.VERSION,encoding='utf-8')
    except OSError: pass
    server=app.AppServer(('127.0.0.1',0),app.Handler)
    port=server.server_address[1]; url=f'http://127.0.0.1:{port}/'
    thread=threading.Thread(target=server.serve_forever,name='rk-http',daemon=True); thread.start()
    deadline=time.time()+10; last=None
    while time.time()<deadline:
        try:
            with urlopen(url,timeout=.8) as r:
                if r.status in (200,302,303): return server,thread,url
        except Exception as exc:
            last=exc; time.sleep(.08)
    try: stop_backend(server)
    except Exception as shutdown_error:
        report_failure('desktop.startup_cleanup',shutdown_error)
        raise RuntimeError('Backend nie wystartował i nie potwierdzono jego zatrzymania.') from shutdown_error
    raise RuntimeError(f'Backend nie wystartował: {last}')


def stop_backend(server) -> None:
    failure=None
    try: server.shutdown()
    except Exception as exc:
        report_failure('desktop.backend_shutdown',exc); failure=exc
    try: server.server_close()
    except Exception as exc:
        report_failure('desktop.backend_close',exc); failure=failure or exc
    if failure is not None: raise RuntimeError('Nie zatrzymano bezpiecznie backendu') from failure
    if not getattr(server,'drain_confirmed',False):raise RuntimeError('Brak potwierdzenia wygaszenia HTTP')


def self_test() -> int:
    server=None
    try:
        server,_thread,url=prepare_backend()
        with urlopen(url,timeout=3) as r:
            data=r.read(8192); ok=r.status==200 and b'RK KANCELARIA' in data
        try:
            import PySide6  # noqa
            qt='OK'
        except Exception as exc:
            qt=f'BRAK: {exc}'
        print('SELFTEST OK' if ok else 'SELFTEST FAIL'); print('Qt:',qt)
        return 0 if ok else 2
    except Exception:
        traceback.print_exc(); return 1
    finally:
        if server is not None: stop_backend(server)
        if not app.stop_worker(15):raise RuntimeError('Nie zatrzymano kolejki OCR podczas self-testu')
        if _SELFTEST_DIR is not None:
            try: shutil.rmtree(_SELFTEST_DIR)
            except FileNotFoundError: log('Katalog testowy już nie istnieje.')
            except OSError as exc: report_failure('desktop.selftest_cleanup',exc); raise


def offline_recovery_dialog() -> int:
    """Explicit operator action before sync/backend startup; no secret in argv."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog
    from rk_core.sync_atomic import pending_sync_journal, recover_interrupted
    root=tk.Tk();root.withdraw();supersede=False
    try:
        if pending_sync_journal(app.DATA_DIR) or app.PENDING_RESTORE_MARKER.exists():
            if messagebox.askyesno('Recovery','Spróbować dokończyć poprzednią operację?',parent=root):
                try:
                    if pending_sync_journal(app.DATA_DIR):msg=recover_interrupted(app.DATA_DIR)
                    else:
                        import rk_sync
                        rk_sync.acquire_app_lock(app.DATA_DIR,'offline_recovery')
                        try:msg=app.apply_pending_restore_if_any()
                        finally:rk_sync.release_app_lock(app.DATA_DIR)
                    messagebox.showinfo('Recovery',msg,parent=root);return 0
                except Exception as exc:messagebox.showerror('Nie dokończono operacji',str(exc),parent=root)
            supersede=messagebox.askyesno('Awaryjne zastąpienie operacji','Zachować poprzednią operację oraz aktywne dane w kwarantannie i wybrać inny pełny snapshot?',parent=root)
            if not supersede:return 1
        path=filedialog.askopenfilename(parent=root,title='Wybierz zaufaną pełną kopię RK KANCELARIA',filetypes=[('Kopie RK','*.rkenc *.zip'),('Wszystkie pliki','*.*')])
        if not path:return 1
        if not messagebox.askyesno('Przywrócenie danych','Zastąpić aktywną bazę i wszystkie dokumenty wybraną kopią? Zamknij inne instancje.',parent=root):return 1
        from rk_core.safe_paths import open_regular
        with open_regular(Path(path)) as f:kind=app.full_snapshot_format(f.read(8))
        encrypted=kind!='ZIP'
        secret='';allow_plaintext=False
        if encrypted:
            secret=simpledialog.askstring('Hasło backupu','Podaj hasło kopii:',show='*',parent=root)
            if not secret:return 1
        else:
            allow_plaintext=messagebox.askyesno('Brak uwierzytelnienia kopii','ZIP bez szyfrowania nie dowodzi autentyczności. Czy potwierdzasz zaufane pochodzenie kopii?',parent=root)
            if not allow_plaintext:return 1
        msg=app.offline_restore_snapshot(Path(path),secret,allow_plaintext=allow_plaintext,supersede=supersede)
        messagebox.showinfo('Recovery',msg+'\nUruchom aplikację ponownie.',parent=root);return 0
    except Exception as exc:
        messagebox.showerror('Recovery przerwane',str(exc),parent=root);return 2
    finally:root.destroy()


def recovery_self_test() -> int:
    """Headless frozen-EXE test with a real synthetic document and raw quarantine."""
    from rk_core.selftest_diagnostics import record
    result = 1
    try:
        record('check isolated test directory')
        if _SELFTEST_DIR is None or app.DATA_DIR.resolve()!=_SELFTEST_DIR.resolve():
            raise RuntimeError('Self-test data directory mismatch')
        record('check recovery dependencies')
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from rk_core.sync_atomic import JOURNAL, RESCUE_DIR
        from rk_core.snapshot_consistency import verify_data_tree
        from rk_core.files import durable_replace
        import hashlib
        if getattr(sys,'frozen',False) or os.name=='nt':
            import tkinter  # check frozen dependency without opening a GUI
        record('probe durable file and directory replacement')
        src=app.DATA_DIR/'replace_probe_src'; dst=app.DATA_DIR/'replace_probe_dst'
        src.write_bytes(b'new'); dst.write_bytes(b'old')
        durable_replace(src,dst)
        if dst.read_bytes()!=b'new' or src.exists():raise RuntimeError('File replacement probe failed')
        dst.unlink()
        src.mkdir();(src/'probe').write_bytes(b'new');durable_replace(src,dst)
        if src.exists() or (dst/'probe').read_bytes()!=b'new':raise RuntimeError('Directory replacement probe failed')
        shutil.rmtree(dst)
        record('prepare and migrate database')
        app.prepare_runtime();app.init_db()
        if not app.stop_worker(15):raise RuntimeError('OCR worker did not stop')
        record('seed synthetic case and document')
        original=b'synthetic document before recovery'
        folder=app.FILES_DIR/'sprawa_1';folder.mkdir(parents=True,exist_ok=True)
        doc=folder/'test.txt';doc.write_bytes(original)
        with app.db() as c:
            c.execute("INSERT INTO cases(id,title,subject) VALUES(1,'Synthetic recovery','Synthetic')")
            c.execute("INSERT INTO documents(case_id,title,stored_name,original_name,file_hash) VALUES(1,'Synthetic document','test.txt','test.txt',?)",(hashlib.sha256(original).hexdigest(),))
        verify_data_tree(app.DB_PATH,app.FILES_DIR,app.DRAFTS_DIR,max_schema=app.SCHEMA_VERSION)
        record('create actual automatic full daily backup')
        password='synthetic-password'
        old_key=os.environ.get('RK_BACKUP_KEY')
        os.environ['RK_BACKUP_KEY']=password
        try:status,location=app.ensure_full_daily_backup(refresh=True)
        finally:
            if old_key is None:os.environ.pop('RK_BACKUP_KEY',None)
            else:os.environ['RK_BACKUP_KEY']=old_key
        if status!='OK':raise RuntimeError('Automatic full backup failed: '+str(location))
        standard=Path(location)
        cipher=standard.read_bytes()
        if app.full_snapshot_format(cipher[:8])!='RKVAULT1':raise RuntimeError('Unexpected automatic backup format')
        raw=app.decrypt_vault(cipher,password)
        if app.full_snapshot_format(raw[:8])!='ZIP':raise RuntimeError('Automatic backup is not a full ZIP')
        legacy=app.DATA_DIR/'legacy-test.rkenc';legacy.write_bytes(app.encrypted_blob(raw,password))
        plain=app.DATA_DIR/'plain-test.zip';plain.write_bytes(raw)
        journal=app.DATA_DIR/JOURNAL
        def verify_restored():
            if journal.exists() or app.PENDING_RESTORE_MARKER.exists():raise RuntimeError('Recovery journal or pending marker not retired')
            if doc.read_bytes()!=original:raise RuntimeError('Restored document differs from snapshot')
            verify_data_tree(app.DB_PATH,app.FILES_DIR,app.DRAFTS_DIR,max_schema=app.SCHEMA_VERSION)
            with app.db() as c:
                if c.execute('SELECT title FROM cases WHERE id=1').fetchone()[0]!='Synthetic recovery':
                    raise RuntimeError('Restored database differs from snapshot')
        for kind,p in (('RKVAULT1',standard),('RKENC1',legacy)):
            record('simulate changed active data and damaged journal: '+kind)
            with app.db() as c:c.execute("UPDATE cases SET title='Changed before recovery' WHERE id=1")
            changed=('changed document '+kind).encode('ascii');doc.write_bytes(changed)
            journal.write_bytes(b'broken journal')
            prior=set((app.DATA_DIR/RESCUE_DIR).glob('*'))
            before=(app.DB_PATH.read_bytes(),doc.read_bytes(),journal.read_bytes())
            def must_refuse(path,secret,allow_plaintext=False):
                try:app.offline_restore_snapshot(path,secret,allow_plaintext=allow_plaintext,supersede=True)
                except (ValueError,RuntimeError):pass
                else:raise RuntimeError('Invalid snapshot was accepted: '+kind)
                after=(app.DB_PATH.read_bytes(),doc.read_bytes(),journal.read_bytes())
                if after!=before or set((app.DATA_DIR/RESCUE_DIR).glob('*'))!=prior or app.PENDING_RESTORE_MARKER.exists():
                    raise RuntimeError('Rejected snapshot changed active data or recovery state')
            record('reject missing password, wrong password, tampered ciphertext and unconfirmed ZIP: '+kind)
            must_refuse(p,'',True)
            must_refuse(p,'wrong-synthetic-password',True)
            tampered=app.DATA_DIR/'tampered-test.rkenc'
            damaged=bytearray(p.read_bytes());damaged[len(damaged)//2]^=1;tampered.write_bytes(damaged)
            must_refuse(tampered,password,True)
            must_refuse(plain,'')
            record('perform offline rescue with explicit supersede: '+kind)
            app.offline_restore_snapshot(p,password,supersede=True)
            record('verify restored document and quarantine: '+kind)
            verify_restored()
            runs=set((app.DATA_DIR/RESCUE_DIR).iterdir())-prior
            if len(runs)!=1:raise RuntimeError('Expected exactly one new rescue run')
            q=runs.pop()/'quarantine'
            if (q/JOURNAL).read_bytes()!=b'broken journal':raise RuntimeError('Original journal not preserved')
            if (q/'dokumenty'/'sprawa_1'/'test.txt').read_bytes()!=changed:raise RuntimeError('Original document not quarantined')
            record('restart database and stop worker: '+kind)
            app.init_db()
            if not app.stop_worker(15):raise RuntimeError('OCR worker did not stop after restore')
            record('OFFLINE RESCUE '+kind+' PASS')
        # Also exercise a healthy destination, without the supersede journal.
        record('ordinary offline restore of actual RKVAULT1 backup')
        with app.db() as c:c.execute("UPDATE cases SET title='Changed before ordinary restore' WHERE id=1")
        app.offline_restore_snapshot(standard,password)
        verify_restored()
        app.init_db()
        if not app.stop_worker(15):raise RuntimeError('OCR worker did not stop after ordinary restore')
        record('OFFLINE ORDINARY RKVAULT1 PASS')
        result=0
    except Exception:
        record('RECOVERY SELF-TEST FAIL\n'+traceback.format_exc())
    finally:
        try:
            if not app.stop_worker(15):raise RuntimeError('OCR worker still active during cleanup')
            if _SELFTEST_DIR is not None and _SELFTEST_DIR.exists():shutil.rmtree(_SELFTEST_DIR)
        except Exception:
            record('SELF-TEST CLEANUP FAIL\n'+traceback.format_exc());result=1
    if result==0:record('RECOVERY SELF-TEST PASS')
    return result


def main() -> int:
    if '--self-test-recovery' in sys.argv:return recovery_self_test()
    if '--self-test' in sys.argv: return self_test()
    if '--recover-snapshot' in sys.argv: return offline_recovery_dialog()
    # Pending restore has priority over automatic device sync.
    if not app.PENDING_RESTORE_MARKER.exists() and not _prestart_sync(): return 4
    try:
        from PySide6.QtCore import QTimer, QUrl, Qt
        from PySide6.QtGui import QIcon, QDesktopServices
        from PySide6.QtWidgets import QApplication, QMainWindow, QFileDialog, QMessageBox
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
    except Exception as exc:
        message_box('RK KANCELARIA — brak komponentu Desktop',
                    'Nie znaleziono PySide6 / Qt WebEngine.\n\nUruchom najpierw INSTALUJ_TRYB_DESKTOP.bat.\n\n'+str(exc),True)
        log('Brak PySide6: '+repr(exc)); return 2

    server=None
    app_lock_acquired=False
    try:
        import rk_sync
        rk_sync.acquire_app_lock(app.DATA_DIR, app.APP_MODE); app_lock_acquired=True
        server,_thread,url=prepare_backend(); log(f'Start Desktop Qt: {url} | tryb={app.APP_MODE} | dane={app.DATA_DIR}')
        qtapp=QApplication(sys.argv); qtapp.setApplicationName('RK KANCELARIA'); qtapp.setOrganizationName('RK KANCELARIA')
        icon_path=app.BASE_DIR/'assets'/'rk_kancelaria.ico'
        if not icon_path.exists(): icon_path=app.BASE_DIR/'assets'/'rk_kancelaria_logo.png'
        icon=QIcon(str(icon_path)) if icon_path.exists() else QIcon()
        if not icon.isNull(): qtapp.setWindowIcon(icon)

        class LocalPage(QWebEnginePage):
            def acceptNavigationRequest(self, target, nav_type, is_main_frame):
                # Interfejs aplikacji pozostaje na lokalnym backendzie. Linki zewnętrzne
                # otwieramy w systemie, aby obca strona nigdy nie zastąpiła RK KANCELARIA.
                if target.scheme() in ('http','https') and target.host() not in ('127.0.0.1','localhost'):
                    QDesktopServices.openUrl(target); return False
                return super().acceptNavigationRequest(target,nav_type,is_main_frame)

        class MainWindow(QMainWindow):
            def __init__(self):
                super().__init__(); self._closing=False; self._close_pending=False; self._close_generation=0; self._page_loading=True
                self.setWindowTitle(f'{app.APP_NAME} {app.VERSION}' + (' — Portable' if app.APP_MODE == 'portable' else ''))
                if not icon.isNull(): self.setWindowIcon(icon)
                self.resize(1480,920); self.setMinimumSize(1024,680)
                self.view=QWebEngineView(self)
                # Profil off-the-record: brak starego cache/cookies między uruchomieniami.
                self.profile=QWebEngineProfile(self)
                self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
                self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
                self.page=LocalPage(self.profile,self.view); self.view.setPage(self.page)
                st=self.view.settings(); st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled,True); st.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled,True); st.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,True)
                self.profile.downloadRequested.connect(self.on_download)
                self.view.renderProcessTerminated.connect(self.render_terminated)
                self.view.loadStarted.connect(lambda: setattr(self,"_page_loading",True))
                # Finished is not the same as successful. A download or failed
                # navigation may leave the current document intact. Its JS must
                # still confirm safe close; an actually loading page still warns.
                self.view.loadFinished.connect(lambda ok: setattr(self,"_page_loading",False))
                # Przycisk „Zamknij program” działa przez lokalny znacznik. Dzięki
                # temu backend nie próbuje ubijać procesu GUI z wątku HTTP.
                self.exit_timer=QTimer(self); self.exit_timer.setInterval(300); self.exit_timer.timeout.connect(self.check_exit_request); self.exit_timer.start()
                self.setCentralWidget(self.view); self.view.setUrl(QUrl(url)); self.showMaximized()

            def check_exit_request(self):
                try:
                    if app.DESKTOP_EXIT_FLAG.exists():
                        app.DESKTOP_EXIT_FLAG.unlink(missing_ok=True)
                        self.close()
                except Exception as exc:
                    log('Błąd obsługi żądania zamknięcia: '+repr(exc))

            def on_download(self, download):
                try:
                    suggested=download.suggestedFileName() or 'dokument'
                    default_dir=Path.home()/'Downloads'; default_dir.mkdir(parents=True,exist_ok=True)
                    path,_=QFileDialog.getSaveFileName(self,'Zapisz dokument',str(default_dir/suggested))
                    if not path:
                        download.cancel(); return
                    dest=Path(path); download.setDownloadDirectory(str(dest.parent)); download.setDownloadFileName(dest.name); download.accept()
                except Exception as exc:
                    log('Błąd pobierania: '+repr(exc)); QMessageBox.warning(self,'RK KANCELARIA','Nie udało się rozpocząć pobierania.\n'+str(exc))

            def render_terminated(self,status,code):
                log(f'Proces renderujący Qt zakończył się: status={status}, code={code}')
                QMessageBox.warning(self,'RK KANCELARIA','Moduł wyświetlania uległ awarii. Zatwierdzone transakcje pozostają w bazie, ale niezapisane zmiany mogły zostać utracone. Sprawdź dane po przeładowaniu.')
                QTimer.singleShot(300,self.view.reload)

            def closeEvent(self,event):
                if self._closing:
                    event.accept(); return
                event.ignore()
                if self._close_pending: return
                self._close_pending=True; self._close_generation+=1
                generation=self._close_generation
                self.view.setEnabled(False)
                deadline=time.monotonic()+20
                def current(): return self._close_pending and generation==self._close_generation
                def finish(ok):
                    if not current(): return
                    self._close_pending=False
                    if not ok:
                        self.view.setEnabled(True)
                        answer=QMessageBox.question(self,'RK KANCELARIA','Nie potwierdzono zapisu wszystkich zmian. Zamknąć mimo ryzyka utraty niezapisanych zmian?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
                        if answer!=QMessageBox.StandardButton.Yes:
                            try: self.page.runJavaScript("if(window.rkCancelClose)window.rkCancelClose()")
                            except Exception as exc: report_failure('desktop.autosave_cancel',exc)
                            return
                    self._closing=True; self.close()
                def poll():
                    if not current(): return
                    if time.monotonic()>=deadline: finish(False); return
                    try: self.page.runJavaScript("typeof window.rkCloseStatus==='function'?window.rkCloseStatus():'unavailable'",received)
                    except Exception as exc: report_failure('desktop.autosave_poll',exc); finish(False)
                def received(result):
                    if not current(): return
                    if result=='saved': finish(True)
                    elif result=='pending': QTimer.singleShot(100,poll)
                    else: finish(False)
                if self._page_loading:finish(False);return
                try: self.page.runJavaScript("typeof window.rkPrepareClose==='function'?window.rkPrepareClose():'unavailable'",received)
                except Exception as exc: report_failure('desktop.autosave_start',exc); finish(False)
                QTimer.singleShot(20000,lambda: finish(False) if current() else None)

        win=MainWindow(); rc=qtapp.exec()
        # GUI już nie działa; dopiero teraz bezpiecznie zatrzymujemy backend i robimy backup.
        time.sleep(.15)
        stop_backend(server)
        if not app.stop_worker(15): raise RuntimeError('Nie zatrzymano kolejki OCR; pominięto backup i synchronizację')
        server=None
        backup_confirmed=False
        try:
            result=app.create_shutdown_backup(); log(f'Backup przy zamykaniu: {result[0]} {result[1]}')
            status,info=app.ensure_full_daily_backup(refresh=True); log(f'Pełny backup: {status} — {info}')
            backup_confirmed=app.backup_ok(result) and status=='OK'
            if not backup_confirmed:message_box('RK KANCELARIA — backup','Nie potwierdzono obu zaszyfrowanych kopii. Automatyczna synchronizacja nie zostanie uruchomiona. Sprawdź klucz i dziennik.',True)
        except Exception as exc:
            report_failure('desktop.shutdown_backup',exc)
            message_box('RK KANCELARIA — backup','Nie potwierdzono wykonania kopii przy zamknięciu. Sprawdź dziennik techniczny.',True)
        log('Zamknięto Desktop Qt.')
        try:
            import rk_sync
            rk_sync.release_app_lock(app.DATA_DIR); app_lock_acquired=False
        except Exception as exc:
            report_failure('desktop.release_lock',exc)
            message_box('RK KANCELARIA — blokada','Nie potwierdzono zwolnienia blokady. Synchronizacja nie została uruchomiona.',True)
            return 1
        if backup_confirmed:_postclose_sync()
        return int(rc) if backup_confirmed else 1
    except Exception as exc:
        details=''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)); log(details)
        if server is not None:
            safe_to_release=True
            try: stop_backend(server)
            except Exception as shutdown_error:
                report_failure('desktop.emergency_shutdown',shutdown_error); safe_to_release=False
            try:
                if not app.stop_worker(15): safe_to_release=False
            except Exception as worker_error:
                report_failure('desktop.emergency_worker',worker_error); safe_to_release=False
            if safe_to_release:
                try: app.require_backup_result(app.create_shutdown_backup())
                except Exception as backup_error: report_failure('desktop.emergency_backup',backup_error)
            else:
                app_lock_acquired=False  # retain OS lease until process termination
        if app_lock_acquired and not app._HTTP_DRAIN_FAILED:
            try:
                import rk_sync
                rk_sync.release_app_lock(app.DATA_DIR)
            except Exception as lock_error: report_failure('desktop.emergency_unlock',lock_error)
        message_box('RK KANCELARIA — błąd uruchamiania',f'Nie udało się uruchomić aplikacji.\n\n{exc}\n\nLog: {LOG_PATH}',True)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
