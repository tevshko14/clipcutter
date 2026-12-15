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


    def test_interruption_is_idempotent(self):
        partial = {"running": True, "contenders": [{"status":"done","titles":["Saved"]}, {"status":"running"}]}
        with db.with_db() as con:
            con.execute("INSERT INTO sessions(id,youtube_url) VALUES('s','')")
            con.execute("INSERT INTO clips(id,session_id,status) VALUES('c','s','exporting')")
            con.execute("INSERT INTO snipcut_jobs(id,input_path,status) VALUES('s','fixture','processing')")
            con.execute("INSERT INTO roughcut_jobs(id,video_path,status,script_text) VALUES('r','v','analyzing','keep')")
            con.execute("INSERT INTO roughcut_jobs(id,video_path,status) VALUES('r2','v','ready')")
            con.execute("INSERT INTO title_races(id,result_json) VALUES('t',?)", (json.dumps(partial),))
            con.commit()
        db.init_db()
        db.init_db()
        with db.with_db() as con:
            for table in ("clips","snipcut_jobs","roughcut_jobs"):
                self.assertEqual(con.execute(f"SELECT count(*) FROM {table} WHERE status='error'").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT script_text FROM roughcut_jobs WHERE id='r'").fetchone()[0], 'keep')
            self.assertEqual(con.execute("SELECT status FROM roughcut_jobs WHERE id='r2'").fetchone()[0], 'ready')
            race = json.loads(con.execute("SELECT result_json FROM title_races WHERE id='t'").fetchone()[0])
            self.assertFalse(race["running"])
            self.assertEqual(race["contenders"][0]["titles"], ["Saved"])
            self.assertEqual(race["contenders"][1]["status"], "error")
