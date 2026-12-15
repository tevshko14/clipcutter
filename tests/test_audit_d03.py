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


    def test_card_changed_after_scan(self):
        import cc_pipeline as pipe
        with db.with_db() as con:
            con.execute("INSERT INTO producer_projects(id,stage,target_date) VALUES('p','scheduled','2025-01-01')")
            con.commit()
        sync = pipe.sync_stage_everywhere
        def reschedule(*args, **kwargs):
            with db.with_db() as con:
                con.execute("UPDATE producer_projects SET target_date='2025-02-01' WHERE id='p'")
                con.commit()
            return sync(*args, **kwargs)
        with patch.object(pipe, 'sync_stage_everywhere', side_effect=reschedule):
            self.assertEqual(pipe.auto_publish_due_scheduled("2025-01-01"), [])
        self.assertEqual(pipe.auto_publish_due_scheduled("2025-02-01"), ["p"])
