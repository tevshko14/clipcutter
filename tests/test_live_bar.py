"""The bar that takes timestamps from any screen while a show is live."""
import datetime as dt
import unittest

import clipcutter as cc


class LiveNowTests(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        self.http = cc.app.test_client()
        self._clear()
        self.addCleanup(self._clear)

    def _clear(self):
        with cc.with_db() as conn:
            conn.execute("DELETE FROM show_entries")
            conn.execute("DELETE FROM shows")
            conn.commit()

    def _show(self, title="Before the bell"):
        return self.http.post("/api/shows", json={"title": title}).get_json()["show_id"]

    def test_only_a_show_that_is_live(self):
        nothing = {"show": None, "entries": []}
        sid = self._show()
        self.assertEqual(self.http.get("/api/live-now").get_json(), nothing)
        self.http.post(f"/api/shows/{sid}/go-live")
        got = self.http.get("/api/live-now").get_json()
        self.assertEqual((got["show"]["id"], got["show"]["title"], got["entries"]), (sid, "Before the bell", []))
        self.assertIsNotNone(dt.datetime.fromisoformat(got["show"]["started_at"]).tzinfo)
        self.http.post(f"/api/shows/{sid}/end")
        self.assertEqual(self.http.get("/api/live-now").get_json(), nothing)

    def test_marks_are_the_same_as_on_the_livestream_page(self):
        sid = self._show()
        self.http.post(f"/api/shows/{sid}/go-live")
        one = self.http.post(f"/api/shows/{sid}/entries", json={"type": "timestamp", "note": "", "elapsed_seconds": 754}).get_json()["entry_id"]
        self.http.post(f"/api/shows/{sid}/entries", json={"type": "clip", "note": "SoFi", "elapsed_seconds": 60})
        self.http.put(f"/api/show-entries/{one}", json={"note": "Meta glasses"})
        bar = self.http.get("/api/live-now").get_json()["entries"]
        self.assertEqual([(e["type"], e["note"], e["elapsed_seconds"]) for e in bar], [("clip", "SoFi", 60), ("timestamp", "Meta glasses", 754)])
        page = self.http.get(f"/api/shows/{sid}").get_json()["entries"]
        self.assertEqual([e["id"] for e in page], [e["id"] for e in bar])

    def test_a_mark_changes_lists_and_keeps_its_name_and_time(self):
        sid = self._show()
        self.http.post(f"/api/shows/{sid}/go-live")
        one = self.http.post(f"/api/shows/{sid}/entries", json={"type": "timestamp", "note": "Santa rally", "elapsed_seconds": 754}).get_json()["entry_id"]
        for show_is in ("live", "over"):
            for kind in ("clip", "timestamp", "clip"):
                self.assertEqual(self.http.put(f"/api/show-entries/{one}", json={"type": kind}).status_code, 200, show_is)
                got = self.http.get(f"/api/shows/{sid}").get_json()["entries"]
                self.assertEqual([(e["id"], e["type"], e["note"], e["elapsed_seconds"]) for e in got], [(one, kind, "Santa rally", 754)])
            self.http.post(f"/api/shows/{sid}/end")
        self.assertEqual(self.http.put(f"/api/show-entries/{one}", json={"type": "other"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
