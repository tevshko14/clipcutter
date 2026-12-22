"""New clips save outside the Desktop; shows already there keep their folder."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_config
import cc_db


class ClipFolder(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.home, self.desk = self.root / "ClipCutter_Clips", self.root / "Desktop"
        self.enterContext(patch.object(cc_db, "DB_PATH", self.root / "clipcutter.db"))
        self.enterContext(patch.object(cc_db, "OUTPUT_DIR", self.home))
        self.enterContext(patch.object(cc_db, "DESKTOP_OUTPUT_DIR", self.desk))
        cc_db.init_db()
        with cc_db.with_db() as conn:
            conn.execute("INSERT INTO sessions (id, youtube_url, video_title, created_at) VALUES ('s1', '', 'Power Hour', '2026-12-23 15:00:00')")
            conn.commit()

    def test_a_new_show_never_touches_the_desktop(self):
        out = cc_db.get_session_output_dir("s1")
        self.assertEqual(out, self.home / "2026-12-23_Power_Hour")
        self.assertTrue((out / "posted").is_dir())
        self.assertFalse(self.desk.exists())

    def test_an_older_show_stays_together(self):
        old = self.desk / "2026-12-23_Power_Hour"
        old.mkdir(parents=True)
        self.assertEqual(cc_db.get_session_output_dir("s1"), old)
        self.assertFalse(self.home.exists())

    def test_a_blocked_desktop_is_not_an_error(self):
        class Blocked:
            def __truediv__(self, _name):
                return self

            def is_dir(self):
                raise PermissionError(1, "Operation not permitted")

        with patch.object(cc_db, "DESKTOP_OUTPUT_DIR", Blocked()):
            self.assertEqual(cc_db.get_session_output_dir("s1").parent, self.home)

    def test_the_real_setting_is_outside_protected_folders(self):
        for name in ("Desktop", "Documents", "Downloads"):
            self.assertNotIn(Path.home() / name, cc_config.OUTPUT_DIR.parents)


if __name__ == "__main__":
    unittest.main()
