import contextlib
import io
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import ingest_kaggle_floorsheet as ingest

class KaggleArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        self.archive=self.root / "evidence"
        self.archive.mkdir()
        self.staging=self.root / "repo" / "data" / "raw" / "kaggle"
        for name,value in [("OWNER_ARCHIVE",self.archive),("REPO_ROOT",self.root/"repo"),("STAGING",self.staging)]:
            p=patch.object(ingest,name,value);p.start();self.addCleanup(p.stop)

    def invoke(self,*args):
        with patch.object(sys,"argv",["script",*args]),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            return ingest.run()

    def make_zip(self,p):
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("test.csv","symbol,price\nTEST,1\n")

    def test_existing_archive_no_download(self):
        p=self.archive/"existing.zip";self.make_zip(p)
        with patch.object(ingest.subprocess,"run") as run:
            self.assertEqual(self.invoke("--archive",str(p)),0)
            run.assert_not_called()
        self.assertTrue((self.staging/"qramkrishna_nepal_stock_exchange_data"/"test.csv").is_file())

    def test_unmounted_no_download(self):
        with patch.object(ingest,"owner_archive_ready",return_value=False),patch.object(ingest.subprocess,"run") as run:
            self.assertEqual(self.invoke("--confirm-download"),2)
            run.assert_not_called()
        self.assertEqual(list(self.archive.iterdir()),[])

    def test_download_archive_first(self):
        def fake(command,check):
            self.assertEqual(pathlib.Path(command[-1]).parent,self.archive)
            self.make_zip(pathlib.Path(command[-1])/"download.zip")
            return type("Result",(),{"returncode":0})()
        with patch.object(ingest,"owner_archive_ready",return_value=True),patch.object(ingest.shutil,"which",return_value="kaggle"),patch.object(ingest.subprocess,"run",side_effect=fake) as run:
            self.assertEqual(self.invoke("--confirm-download"),0)
            self.assertEqual(self.invoke("--confirm-download"),2)
            self.assertEqual(run.call_count,1)
        self.assertTrue((self.archive/ingest.KAGGLE_ARCHIVE_DIR/"download.zip").is_file())

if __name__=="__main__":
    unittest.main()
