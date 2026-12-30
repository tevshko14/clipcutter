"""A video is published and its best Short gets made: which one, with which AI, and what happens when it can't."""
import json
import unittest
from unittest import mock

import cc_db
import cc_live_shorts as live
import cc_pipeline as pipe
import cc_publish_shorts as pub
import cc_short_ideas as ideas
import cc_short_rejects as rejects
import cc_short_source as source
import cc_shorts as sh
import cc_shorts_director as sdir
import clipcutter as cc
from cc_db import with_db

PLAN = {"name": "your Claude plan", "cost": "no extra cost"}


class Published(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc_db.init_db()

    def setUp(self):
        for patch in (mock.patch.dict(cc.app.config, TESTING=True), mock.patch.object(live, "ai_in_use", return_value=PLAN)):
            patch.start()
            self.addCleanup(patch.stop)
        self.web = cc.app.test_client()
        rejects._table()
        self.empty()
        self.addCleanup(self.empty)
        self.edited, self.rendered = [], []

        def edit(sid, task=None, plan_only=False):
            self.assertTrue(plan_only, "nobody asked for this one, so no paid key")
            self.edited.append(sid)

        self.edit = self.enterContext(mock.patch.object(ideas, "edit", side_effect=edit))
        self.enterContext(mock.patch.object(ideas, "render", side_effect=self.rendered.append))
        self.mine = self.enterContext(mock.patch.object(sh, "mine_shorts_from_roughcut", return_value={"jobs": []}))
        self.card("old", stage="published")
        pub.ensure_table()

    def empty(self):
        with with_db() as conn:
            for table in ("short_jobs", "short_answers", "short_rejects", "roughcut_jobs"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("DELETE FROM producer_projects WHERE id LIKE 'pubtest%'")
            conn.execute("DROP TABLE IF EXISTS publish_shorts")
            conn.commit()
        pub.set_on(True)

    def card(self, name, stage="scheduled", roughcut=True):
        with with_db() as conn:
            if roughcut:
                clips = [{"src_start": 100, "src_end": 160, "tl_start": 0}, {"src_start": 200, "src_end": 400, "tl_start": 60}, {"src_start": 900, "src_end": 990, "tl_start": 260}]
                conn.execute("INSERT INTO roughcut_jobs (id, video_path, video_filename, timeline_json) VALUES (?,?,?,?)", (f"rc_{name}", "/none.mp4", "rec 8.mp4", json.dumps({"clips": clips})))
            conn.execute("INSERT INTO producer_projects (id, title, ticker, stage, status, roughcut_job_id) VALUES (?,?,?,?,?,?)",
                         (f"pubtest_{name}", f"Video {name}", "ABC", stage, "published" if stage == "published" else "idle", f"rc_{name}" if roughcut else ""))
            conn.commit()
        return f"pubtest_{name}"

    def idea(self, name, title, score, stage="idea"):
        return sh.create_short_job(source_kind="roughcut", source_id=f"rc_{name}", ticker="ABC", title=title, layout="presenter_cutout", lifecycle_stage=stage,
                                   spec={"editorial_score": score, "take_summary": title, "segments": [{"start": 210, "end": 230}, {"start": 233, "end": 240}, {"start": 910, "end": 930}]})["id"]

    def publish(self, name):
        pipe.sync_stage_everywhere("published", project_id=f"pubtest_{name}")

    def stage(self, sid):
        return sh.get_short_job(sid)["lifecycle_stage"]

    def state(self, name):
        with with_db() as conn:
            return dict(conn.execute("SELECT * FROM publish_shorts WHERE card = ?", (f"pubtest_{name}",)).fetchone())

    def lines(self):
        return self.web.get("/api/shorts/published").get_json()["lines"]

    def test_the_best_idea_is_made_and_the_rest_wait(self):
        self.card("a")
        low, best = self.idea("a", "Low", 71), self.idea("a", "Best", 90)
        self.assertFalse(pub.step(), "not published yet")
        self.publish("a")
        self.assertTrue(pub.step())
        self.assertEqual((self.edited, self.rendered), ([best], [best]))
        self.assertEqual((self.stage(best), self.stage(low)), ("active", "idea"))
        self.mine.assert_not_called()
        self.assertEqual(ideas._answers(), {}, "this wasn't his yes, so the AI doesn't learn it as one")
        self.publish("a")
        self.assertFalse(pub.step(), "once per video")

    def test_videos_published_before_are_left_alone(self):
        self.idea("old", "Old", 99)
        self.assertFalse(pub.step())
        self.assertEqual(self.state("old")["state"], pub.BEFORE)

    def test_no_ideas_left_means_one_new_search_on_the_plan(self):
        self.card("a")
        self.idea("a", "He said no", 95, stage="passed")
        self.mine.side_effect = lambda *a, **k: self.idea("a", "Fresh", 80)
        self.publish("a")
        pub.step()
        self.mine.assert_called_once_with("rc_a", plan_only=True)
        self.assertEqual(sh.get_short_job(self.edited[0])["title"], "Fresh")

    def test_an_idea_that_only_ran_out_of_days_still_counts(self):
        self.card("a")
        sid = self.idea("a", "Waited", 80)
        with with_db() as conn:
            conn.execute("UPDATE short_jobs SET updated_at = datetime('now', '-5 days') WHERE id = ?", (sid,))
            conn.commit()
        rejects.sweep()
        self.assertEqual(self.stage(sid), "passed")
        self.publish("a")
        pub.step()
        self.assertEqual((self.edited, self.stage(sid)), ([sid], "active"))
        self.assertNotIn(sid, rejects.timed_out())

    def test_a_video_he_took_a_short_from_is_done(self):
        self.card("a")
        self.idea("a", "His", 80, stage="scheduled"), self.idea("a", "Other", 90)
        self.publish("a")
        pub.step()
        self.assertEqual((self.edited, self.lines()), ([], []))

    def test_the_plan_is_away(self):
        self.card("a")
        sid = self.idea("a", "Best", 90)
        self.publish("a")
        self.edit.side_effect = live.PlanAway("limit")
        pub.step()
        self.assertEqual(self.stage(sid), "idea", "back where it was")
        self.assertEqual([(x["state"], x["note"]) for x in self.lines()], [("waiting", pub.AWAY)])
        self.assertFalse(pub.step(), "not again right away")
        self.edit.side_effect = None
        self.web.post("/api/shorts/published", json={"again": "pubtest_a"})
        self.assertTrue(pub.step())
        self.assertEqual((self.rendered, self.lines()), ([sid], []))
        with mock.patch.object(live, "ai_in_use", return_value={"name": "your Gemini key", "cost": ""}):
            self.card("b"), self.idea("b", "B", 90), self.publish("b")
            pub.step()
        self.assertEqual((self.state("b")["state"], len(self.rendered)), ("waiting", 1))

    def test_nothing_starts_while_he_is_live(self):
        self.card("a"), self.idea("a", "Best", 90), self.publish("a")
        self.assertFalse(pub.step(lambda: True))
        self.assertEqual((self.edited, self.state("a")["state"]), ([], "waiting"))
        self.assertTrue(pub.step(lambda: False))
        self.card("b"), self.idea("b", "B", 90), self.publish("b")
        live_now = iter([False, True, False])
        with mock.patch.object(pub.time, "sleep"):
            pub.step(lambda: next(live_now))
        self.assertEqual(len(self.rendered), 2, "a stream that starts during the edit only delays making the video")

    def test_no_short_says_why_and_can_be_closed(self):
        self.card("a"), self.publish("a")
        pub.step()
        self.assertEqual([(x["state"], x["title"]) for x in self.lines()], [("failed", "Video a")])
        self.assertIn("no moment", self.lines()[0]["note"])
        self.web.post("/api/shorts/published", json={"close": "pubtest_a"})
        self.assertEqual(self.lines(), [])
        self.card("b", roughcut=False), self.publish("b")
        pub.step()
        self.assertIn("no rough cut", self.lines()[0]["note"])
        self.card("c"), self.publish("c")
        self.mine.side_effect = FileNotFoundError("gone")
        pub.step()
        self.assertIn("isn't where it was", self.lines()[0]["note"])

    def test_the_switch(self):
        self.assertFalse(self.web.post("/api/shorts/published", json={"on": False}).get_json()["on"])
        self.card("a"), self.idea("a", "Best", 90), self.publish("a")
        self.assertFalse(pub.step())
        self.web.post("/api/shorts/published", json={"on": True})
        self.assertFalse(pub.step(), "what he published while it was off isn't made up for")

    def test_closing_halfway(self):
        self.card("a")
        sid = self.idea("a", "Best", 90)
        self.publish("a")
        self.edit.side_effect = KeyboardInterrupt  # ClipCutter is closed
        with self.assertRaises(KeyboardInterrupt):
            pub.step()
        self.assertEqual(self.stage(sid), "active")
        pub.recover()
        self.assertEqual((self.stage(sid), self.state("a")["state"]), ("idea", "waiting"))
        self.edit.side_effect = None
        pub.step()
        self.assertEqual(self.rendered, [sid])

    def test_a_rejected_one_teaches_the_picker(self):
        self.card("a")
        sid = self.idea("a", "Dull moment", 90)
        self.publish("a")
        pub.step()
        sh.update_short_job(sid, status="ready")
        rejects.reject(sid, ["boring"], "")
        self.assertIn("Dull moment", ideas.taste_block().split("HE SAID NO TO")[1])

    def test_only_the_plan_is_asked(self):
        with mock.patch.object(live, "plan_json", side_effect=live.PlanAway("limit")) as plan, mock.patch("cc_title_lab._call_gemini_json") as paid:
            with self.assertRaises(live.PlanAway):
                sdir._call_director_llm("p", True)
            with self.assertRaises(live.PlanAway):
                sh._call_short_miner_llm("p", plan_only=True)
        self.assertEqual((plan.call_count, paid.call_count), (2, 0))

    def test_where_it_was_cut_from(self):
        self.card("a")
        sid = self.idea("a", "Best", 90)
        self.assertEqual(source.of(sh.get_short_job(sid)), {"kind": "video", "title": "Video a", "at": [70, 270]})
        self.assertEqual(self.web.get("/api/shorts/ideas").get_json()["ideas"][0]["source"]["title"], "Video a")
        with with_db() as conn:
            conn.execute("INSERT OR REPLACE INTO sessions (id, youtube_url, video_title) VALUES ('s9', 'x', 'Red Day')")
            conn.execute("INSERT OR REPLACE INTO clips (id, session_id, note, center_seconds, window_seconds, start_seconds, end_seconds) VALUES ('c9', 's9', 'abc', 0, 0, 4000, 4100)")
            conn.commit()
        stream = {"source_kind": "live_draft", "source_id": "s9", "spec": {"live_clips": ["c9"], "source_video": "/x/joined.mp4"}}
        self.assertEqual(source.of(stream), {"kind": "stream", "title": "Red Day", "at": [4000]})
        self.assertEqual(source.of({"source_kind": "edited_short", "source_id": "e", "spec": {"source_video": "/x/My edit.mp4"}}), {"kind": "file", "title": "My edit", "at": []})
        self.assertIsNone(source.of({"source_kind": "roughcut", "source_id": "gone", "spec": {}}))


if __name__ == "__main__":
    unittest.main()
