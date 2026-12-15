import json
import unittest
from unittest.mock import patch, Mock
from tempfile import TemporaryDirectory
from pathlib import Path
import cc_db as db


class DataTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(db, 'DB_PATH', root/'fixture.db'))
        self.enterContext(patch.object(db, 'APP_DIR', root))
        db.init_db()
        self.root = root


    def test_duplicate_and_early_failure(self):
        import cc_shorts as sh
        with db.with_db() as con:
            con.execute("INSERT INTO short_jobs(id,status) VALUES('s','draft')")
            con.commit()
        with patch.object(sh.threading, "Thread") as thread:
            sh.start_render_short_job('s')
            sh.start_render_short_job('s')
            thread.return_value.start.assert_called_once()
            with patch.object(sh, "render_short_job_sync", side_effect=OSError("full")):
                thread.call_args.kwargs["target"]()
        saved = sh.get_short_job("s")
        self.assertEqual(saved["status"], "error")
        self.assertEqual(saved["error_text"], "full")
