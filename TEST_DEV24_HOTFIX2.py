"""Full snapshot format dispatch and GUI consent regressions; synthetic data only."""
from __future__ import annotations
import io
import os
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

PASSWORD='synthetic-password'


def sample_zip():
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:z.writestr('synthetic.txt',b'synthetic test bytes')
    return out.getvalue()


class FormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app
        cls.app=app
        cls.raw=sample_zip()
        cls.standard=app.encrypt_vault(cls.raw,PASSWORD)
        cls.legacy=app.encrypted_blob(cls.raw,PASSWORD)

    def test_both_formats_round_trip(self):
        for kind,blob in [('RKVAULT1',self.standard),('RKENC1',self.legacy)]:
            with self.subTest(kind=kind):
                self.assertEqual(self.app.full_snapshot_format(blob[:8]),kind)
                self.assertEqual(self.app.decode_full_snapshot(blob,PASSWORD),self.raw)

    def test_no_downgrade_on_password_or_tampering(self):
        for blob in (self.standard,self.legacy):
            damaged=bytearray(blob);damaged[len(damaged)//2]^=1
            for data,secret in ((blob,''),(blob,'incorrect-password'),(bytes(damaged),PASSWORD),(blob[:8],PASSWORD)):
                with self.subTest(header=data[:8],length=len(data),secret=bool(secret)):
                    with self.assertRaises((ValueError,RuntimeError)):
                        self.app.decode_full_snapshot(data,secret,allow_plaintext=True)

    def test_zip_requires_explicit_consent(self):
        self.assertEqual(self.app.full_snapshot_format(self.raw[:8]),'ZIP')
        with self.assertRaises(RuntimeError):self.app.decode_full_snapshot(self.raw,'')
        self.assertEqual(self.app.decode_full_snapshot(self.raw,'',allow_plaintext=True),self.raw)

    def test_unknown_and_database_only_refused(self):
        for blob in (b'',b'RKVAULT',b'RKENC',b'SQLite format 3\0',b'PK\x05\x06',self.app.encrypted_blob(b'SQLite format 3\0',PASSWORD),self.app.encrypt_vault(b'SQLite format 3\0',PASSWORD)):
            with self.subTest(header=blob[:8]):
                with self.assertRaises(ValueError):self.app.decode_full_snapshot(blob,PASSWORD,allow_plaintext=True)

    def test_invalid_inputs_rejected_before_application_lease(self):
        import rk_sync
        with tempfile.TemporaryDirectory() as td, patch.object(rk_sync,'acquire_app_lock') as acquire:
            path=Path(td)/'test.rkenc'
            for blob,secret,allow in ((self.standard,'incorrect-password',True),(self.legacy,'',True),(self.raw,'',False),(b'unknown',PASSWORD,True)):
                path.write_bytes(blob)
                with self.assertRaises((ValueError,RuntimeError)):
                    self.app.offline_restore_snapshot(path,secret,allow_plaintext=allow,supersede=True)
            acquire.assert_not_called()


class DialogTests(unittest.TestCase):
    def test_password_dialog_for_both_formats_and_explicit_zip_consent(self):
        import desktop
        from rk_core import sync_atomic
        for header,expected_kind,consent in ((b'RKVAULT1','encrypted',True),(b'RKENC1xx','encrypted',True),(b'PK\x03\x04xxxx','plain',True),(b'PK\x03\x04xxxx','plain',False),(b'unknown!','unknown',False)):
            with self.subTest(header=header,consent=consent),tempfile.TemporaryDirectory() as td:
                root=Path(td);selected=root/'test.rkenc';selected.write_bytes(header)
                tk=types.ModuleType('tkinter');tk.Tk=Mock(return_value=Mock())
                tk.filedialog=Mock();tk.filedialog.askopenfilename.return_value=str(selected)
                tk.simpledialog=Mock();tk.simpledialog.askstring.return_value=PASSWORD
                tk.messagebox=Mock();tk.messagebox.askyesno.side_effect=[True,consent]
                with patch.dict(sys.modules,{'tkinter':tk}),patch.object(sync_atomic,'pending_sync_journal',return_value=None),patch.object(desktop.app,'DATA_DIR',root),patch.object(desktop.app,'PENDING_RESTORE_MARKER',root/'pending'),patch.object(desktop.app,'offline_restore_snapshot',return_value='OK') as restore:
                    rc=desktop.offline_recovery_dialog()
                    if expected_kind=='encrypted':
                        self.assertEqual(rc,0);tk.simpledialog.askstring.assert_called_once()
                        self.assertEqual(tk.messagebox.askyesno.call_count,1)
                        restore.assert_called_once_with(selected,PASSWORD,allow_plaintext=False,supersede=False)
                    elif expected_kind=='plain':
                        tk.simpledialog.askstring.assert_not_called();self.assertEqual(tk.messagebox.askyesno.call_count,2)
                        if consent:
                            self.assertEqual(rc,0);restore.assert_called_once_with(selected,'',allow_plaintext=True,supersede=False)
                        else:self.assertEqual(rc,1);restore.assert_not_called()
                    else:
                        self.assertEqual(rc,2);tk.simpledialog.askstring.assert_not_called();restore.assert_not_called()
                        tk.messagebox.showerror.assert_called_once()
                    tk.Tk.return_value.destroy.assert_called_once()


if __name__=='__main__':unittest.main(verbosity=2)
