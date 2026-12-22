"""The Planner shows every card, however many there are."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class PlannerCards(unittest.TestCase):
    def setUp(self):
        import clipcutter as cc
        cc.init_db()
        self.cc = cc
        self.ids = [f"cards_test_{i:03d}" for i in range(120)]
        self.sql("INSERT INTO producer_projects (id, ticker, title, stage, target_date, updated_at) "
                 "VALUES (?, 'TEST', 'Published video', 'published', '2026-12-04', '2026-01-01 00:00:00')")
        self.addCleanup(self.sql, "DELETE FROM producer_projects WHERE id = ?")

    def sql(self, q):
        with self.cc.with_db() as conn:
            conn.executemany(q, [(i,) for i in self.ids])
            conn.commit()

    def test_old_published_videos_stay_on_the_calendar(self):
        self.cc.app.config["TESTING"] = True
        shown = {p["id"] for p in self.cc.app.test_client().get("/api/producer/projects").get_json()["projects"]}
        self.assertEqual(set(self.ids) - shown, set())


if __name__ == "__main__":
    unittest.main()
