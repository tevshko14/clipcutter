"""The version number and change log, and the check that keeps them up to date."""
import datetime as dt
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import cc_changelog as log
import check_version as cv


class ChangeLog(unittest.TestCase):
    def test_every_entry_is_complete_and_newest_first(self):
        versions = [tuple(int(n) for n in r["version"].split(".")) for r in log.RELEASES]
        self.assertTrue(all(len(v) == 3 for v in versions))
        self.assertEqual(versions, sorted(set(versions), reverse=True))
        dates = [dt.date.fromisoformat(r["date"]) for r in log.RELEASES]
        self.assertEqual(dates, sorted(dates, reverse=True))
        for r in log.RELEASES:
            self.assertTrue(r["title"].strip() and r["changes"], r["version"])
            for kind, text in r["changes"]:
                self.assertIn(kind, log.KINDS)
                self.assertTrue(text.strip())

    def test_the_app_serves_it(self):
        import clipcutter as cc
        d = cc.app.test_client().get("/api/changelog", base_url="http://127.0.0.1:5557").get_json()
        self.assertEqual(d["version"], log.RELEASES[0]["version"])
        self.assertEqual(len(d["releases"]), len(log.RELEASES))
        self.assertEqual(d["releases"][0]["changes"][0]["text"], log.RELEASES[0]["changes"][0][1])


class VersionCheck(unittest.TestCase):
    def test_reads_the_newest_version_from_the_real_file(self):
        source = (ROOT / "cc_changelog.py").read_text(encoding="utf-8")
        self.assertEqual(".".join(map(str, cv.read_version(source))), log.VERSION)
        self.assertEqual(cv.read_version(""), ())

    def test_a_change_needs_a_higher_version(self):
        self.assertIn("still 6.1.0", cv.problem(["cc_db.py"], (6, 1, 0), (6, 1, 0)))
        self.assertTrue(cv.problem(["cc_db.py"], (6, 1, 0), (6, 2, 0)))
        self.assertTrue(cv.problem(["cc_db.py"], (), ()))
        self.assertEqual(cv.problem(["cc_db.py"], (6, 10, 0), (6, 9, 0)), "")
        self.assertEqual(cv.problem([], (6, 1, 0), (6, 1, 0)), "")

    def test_finds_what_differs_from_the_installed_app(self):
        with TemporaryDirectory() as t:
            root, live = Path(t) / "root", Path(t) / "live"
            for base in (root, live):
                (base / "motion_engine/src").mkdir(parents=True)
                (base / "same.py").write_text("1")
                (base / "motion_engine/src/A.tsx").write_text("1")
            self.assertEqual(cv.changed_since_installed(root, live), [])
            (root / "motion_engine/src/A.tsx").write_text("2")
            (root / "added.py").write_text("1")
            (root / "notes.md").write_text("not part of the app")
            self.assertEqual(cv.changed_since_installed(root, live), ["added.py", "motion_engine/src/A.tsx"])


if __name__ == "__main__":
    unittest.main()
