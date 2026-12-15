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


    def test_related_rows_and_only_owned_cache(self):
        import clipcutter as cc
        with db.with_db() as con:
            con.execute("INSERT INTO sessions(id,youtube_url) VALUES('s','')")
            con.execute("INSERT INTO shows(id,title,generated_session_id) VALUES('a','show','s')")
            con.execute("INSERT INTO suggestions(id,session_id) VALUES('suggestion','s')")
            con.execute("INSERT INTO clips(id,session_id,status) VALUES('one','s','ready')")
            con.commit()
        (self.root/'s').mkdir()
        (self.root/'other').mkdir()
        with patch.object(cc, "SESSIONS_DIR", self.root), cc.app.test_request_context():
            self.assertTrue(cc.api_delete_session("s").get_json()["ok"])
            self.assertEqual(cc.api_delete_session("other")[1], 404)
        self.assertTrue((self.root/'other').exists())
        self.assertFalse((self.root/'s').exists())
        with db.with_db() as con:
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(con.execute("SELECT generated_session_id FROM shows").fetchone()[0], "")
