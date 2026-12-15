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


    def test_late_rewrite_cannot_erase_saved_draft(self):
        import cc_x_threads as xt
        old = xt._ensure_x_row("p")["strategy_json"]
        xt._save_rewrite_if_current("p", old, {"posts":["hand edit"]}, "a")
        with self.assertRaisesRegex(ValueError, "changed"):
            xt._save_rewrite_if_current("p", old, {"posts":["stale"]}, "b")
        saved = xt._ensure_x_row("p")
        self.assertEqual(json.loads(saved["strategy_json"])["posts"], ["hand edit"])
        self.assertEqual(saved["agy_conversation_id"], "a")
