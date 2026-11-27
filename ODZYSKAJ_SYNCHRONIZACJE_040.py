#!/usr/bin/env python3
"""Uruchom tylko po zamknięciu obu aplikacji; najpierw sprawdź backup."""
from __future__ import annotations
import argparse
import os
from getpass import getpass
from pathlib import Path
from rk_core.sync_atomic import pending_sync_journal,recover_interrupted


def main():
    p=argparse.ArgumentParser()
    p.add_argument('data_dir',type=Path,help='Katalog Data instalacji, w którym wystąpiła awaria')
    p.add_argument('--restore',action='store_true',help='Potwierdź przywrócenie stanu sprzed synchronizacji')
    p.add_argument('--snapshot',type=Path,help='Jawnie wybrany pełny snapshot ZIP lub RKENC')
    p.add_argument('--allow-plaintext',action='store_true',help='Potwierdź zaufane pochodzenie niezaszyfrowanego ZIP')
    a=p.parse_args()
    if a.snapshot:
        if not a.restore:print('Brak --restore; nic nie zmieniono.');return
        os.environ['SPRAWNIK_DATA_DIR']=str(a.data_dir.resolve())
        import app
        from rk_core.safe_paths import open_regular
        with open_regular(a.snapshot) as f:encrypted=f.read(6)==b'RKENC1'
        secret=getpass('Hasło kopii: ') if encrypted else ''
        print(app.offline_restore_snapshot(a.snapshot,secret,allow_plaintext=a.allow_plaintext));return
    journal=pending_sync_journal(a.data_dir)
    if not journal:
        print('Brak niedokończonej synchronizacji.');return
    print('Znaleziono dziennik:',journal)
    print('Zamknij RK KANCELARIA i wykonaj osobną kopię katalogu Data.')
    if not a.restore:
        print('Nic nie zmieniono. Po kontroli uruchom ponownie z --restore.');return
    print(recover_interrupted(a.data_dir))

if __name__=='__main__':main()
