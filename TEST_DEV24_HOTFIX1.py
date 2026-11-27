"""Source/frozen-test parity and Windows replacement retry semantics."""
from __future__ import annotations
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from rk_core.files import _move_with_retry, durable_replace

ROOT = Path(__file__).resolve().parent


class ReplaceTests(unittest.TestCase):
    def test_only_transient_sharing_errors_retried(self):
        move = Mock(side_effect=[False, False, True])
        error = Mock(side_effect=[32, 33]); sleep = Mock()
        _move_with_retry(move, error, OSError, 'a', 'b', sleep=sleep)
        self.assertEqual(move.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertTrue(all(call.args == ('a', 'b', 0x1 | 0x8) for call in move.call_args_list))

    def test_permanent_error_is_not_retried(self):
        move = Mock(return_value=False); sleep = Mock()
        with self.assertRaises(OSError):
            _move_with_retry(move, lambda: 5, OSError, 'a', 'b', sleep=sleep)
        move.assert_called_once(); sleep.assert_not_called()

    def test_retry_is_bounded(self):
        move = Mock(return_value=False); sleep = Mock()
        with self.assertRaises(OSError):
            _move_with_retry(move, lambda: 32, OSError, 'a', 'b', sleep=sleep)
        self.assertEqual(move.call_count, 5)
        self.assertEqual(sleep.call_count, 4)

    def test_real_closed_sqlite_replacement(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = (Path(td)/x for x in ('source.db', 'target.db'))
            for path, number in ((src, 7), (dst, 1)):
                c = sqlite3.connect(path)
                try:
                    c.execute(f'PRAGMA user_version={number}'); c.commit()
                finally: c.close()
            durable_replace(src, dst)
            self.assertFalse(src.exists())
            c = sqlite3.connect(dst)
            try: self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0], 7)
            finally: c.close()


class DesktopRecoveryTests(unittest.TestCase):
    def test_full_source_launcher_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); log = root/'recovery.log'
            env = dict(os.environ, LOCALAPPDATA=str(root), APPDATA=str(root),
                       RK_SELFTEST_LOG=str(log), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
            cp = subprocess.run([sys.executable, str(ROOT/'RK_KANCELARIA_DESKTOP.pyw'), '--self-test-recovery'],
                                cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
            diagnostic = log.read_text('utf-8') if log.exists() else 'No diagnostic log'
            self.assertEqual(cp.returncode, 0, cp.stdout+'\n'+cp.stderr+'\n'+diagnostic)
            self.assertIn('RECOVERY SELF-TEST PASS', diagnostic)
            self.assertIn('verify restored document and quarantine', diagnostic)
            for marker in ('OFFLINE RESCUE RKVAULT1 PASS','OFFLINE RESCUE RKENC1 PASS','OFFLINE ORDINARY RKVAULT1 PASS'):
                self.assertIn(marker,diagnostic)
            self.assertEqual(list((root/'RK_KANCELARIA'/'Testy').glob('selftest_*')), [])


if __name__ == '__main__': unittest.main(verbosity=2)
