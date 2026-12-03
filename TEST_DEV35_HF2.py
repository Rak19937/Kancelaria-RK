"""HF2 regression; no real office data and no GUI required."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent


class DownloadStateTests(unittest.TestCase):
    def test_javascript_download_state(self):
        subprocess.run(['node', str(ROOT/'TEST_DEV35_HF2.cjs')], cwd=ROOT, check=True, timeout=30)

    def test_artifact_names(self):
        source = (ROOT/'.github/workflows/aktualizacja-dev5.yml').read_text('utf-8')
        self.assertEqual(source.count('RK_KANCELARIA_050_DEV4_BILLING_RC1_PORTABLE.zip'), 2)
        self.assertEqual(source.count('RK-KANCELARIA-050-DEV4-BILLING-RC1-TEST-ONLY'), 1)
        self.assertNotIn('RK_KANCELARIA_050_DEV24_PORTABLE.zip', source)

    def test_qt_finished_load_releases_loading_flag(self):
        source = (ROOT/'desktop.py').read_text('utf-8')
        self.assertIn('self.view.loadFinished.connect(lambda ok: setattr(self,"_page_loading",False))', source)
        # A failed/absent JS confirmation must still show the original warning.
        self.assertIn("else: finish(False)", source)
        self.assertIn("if self._page_loading:finish(False);return", source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
