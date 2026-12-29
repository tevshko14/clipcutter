"""Shorts he turns down: the list, the move after three days, and what the next ones are told."""
import unittest
from unittest import mock

import cc_db
import cc_live_shorts as live
import cc_short_cut as cut
import cc_short_ideas as ideas
import cc_short_rejects as rejects
import cc_shorts as sh
import cc_shorts_director as sdir
import clipcutter as cc
from cc_db import with_db


class Rejects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc_db.init_db()  # as at every start of the app

    def setUp(self):
        patch = mock.patch.dict(cc.app.config, TESTING=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.web = cc.app.test_client()
        rejects._table()
        self.empty()
        self.addCleanup(self.empty)

    def empty(self):
        with with_db() as conn:
            for table in ("short_jobs", "short_answers", "short_rejects"):
                conn.execute(f"DELETE FROM {table}")
            conn.commit()
        rejects.set_on(True)

    def short(self, title="Made up", stage="active", days=0.0, status="ready", kind="live_draft", **spec):
        spec = {"take_summary": f"{title} matters", "hook_line": f"{title} opens", "closing_line": f"{title} ends", "beats": [{"kind": "motion"}] * 4,
                "segments": [{"start": 0, "end": 10}, {"start": 40, "end": 60}], "duration_est_sec": 30, **spec}
        sid = sh.create_short_job(source_kind=kind, source_id="s1", ticker="ABC", title=title, layout="presenter_cutout", spec=spec, lifecycle_stage=stage)["id"]
        with with_db() as conn:
            conn.execute("UPDATE short_jobs SET status = ?, updated_at = datetime('now', ?) WHERE id = ?", (status, f"-{days * 24} hours", sid))
            conn.commit()
        return sid

    def stage(self, sid):
        return sh.get_short_job(sid)["lifecycle_stage"]

    def reject(self, sid, *reasons, **body):
        return self.web.post(f"/api/shorts/jobs/{sid}/reject", json={"reasons": list(reasons), **body})

    def view(self):
        return self.web.get("/api/shorts/rejected").get_json()

    def test_several_reasons_and_own_words(self):
        sid = self.short()
        res = self.reject(sid, "graphics", "bad_cut", note="too\nbusy").get_json()
        self.assertEqual(res["job"]["lifecycle_stage"], "rejected")
        self.assertEqual({k: res["rows"][sid][k] for k in ("reasons", "note", "auto")}, {"reasons": ["bad_cut", "graphics"], "note": "too busy", "auto": False})
        self.assertIn(sid, [j["id"] for j in self.web.get("/api/shorts/jobs").get_json()["jobs"]])

    def test_no_reason_is_fine_and_a_made_up_one_is_not(self):
        sid = self.short()
        self.assertEqual(self.reject(sid, "nonsense").status_code, 400)
        self.assertEqual(self.stage(sid), "active")
        self.assertEqual(self.reject(sid).status_code, 200)
        self.assertEqual((rejects.lessons("cut"), rejects.lessons("edit"), rejects.pick_nos()), ("", "", {}))

    def test_what_cannot_be_rejected(self):
        self.assertEqual(self.reject("sh_gone").status_code, 404)
        self.assertEqual(self.reject(self.short(stage="idea")).status_code, 404)
        self.assertEqual(self.reject(self.short(status="rendering")).status_code, 400)
        sid = self.short()
        self.assertEqual(self.web.put(f"/api/shorts/jobs/{sid}", json={"lifecycle_stage": "rejected"}).status_code, 400)

    def test_bring_back_forgets_it_and_gives_three_new_days(self):
        sid = self.short(days=5)
        self.assertEqual(rejects.sweep(), 1)
        self.assertEqual(self.reject(sid, undo=True).get_json()["job"]["lifecycle_stage"], "active")
        self.assertEqual(self.view()["rows"], {})
        self.assertEqual(rejects.sweep(), 0)
        self.assertEqual(self.reject(sid, undo=True).status_code, 404)

    def test_only_what_waited_three_days_moves(self):
        old, fresh = self.short(days=3.1), self.short(days=2.9)
        making, his, posted = self.short(days=9, status="rendering"), self.short(days=9, kind="edited_short"), self.short(days=9)
        yes, idea, no = self.short(days=9, stage="scheduled"), self.short(days=9, stage="idea"), self.short(days=9, stage="passed")
        with with_db() as conn:
            conn.execute("UPDATE short_jobs SET posted_x = 1 WHERE id = ?", (posted,))
            conn.commit()
        self.assertEqual(rejects.sweep(), 2)
        self.assertEqual([self.stage(s) for s in (old, fresh, making, his, posted, yes, idea, no)],
                         ["rejected", "active", "active", "active", "active", "scheduled", "passed", "passed"])
        self.assertTrue(self.view()["rows"][old]["auto"])
        self.assertNotIn(idea, self.view()["rows"])
        self.assertEqual({i["id"]: i["waited"] for i in ideas.listing("passed")}, {idea: True, no: False})
        self.assertTrue(ideas.undo_no(idea))
        self.assertEqual((self.stage(idea), rejects.sweep()), ("idea", 0))

    def test_the_switch(self):
        sid = self.short(days=9)
        self.assertFalse(self.web.post("/api/shorts/rejected", json={"on": False}).get_json()["on"])
        self.assertEqual((rejects.sweep(), self.stage(sid)), (0, "active"))

    def test_running_out_of_days_teaches_nothing_until_he_says_why(self):
        sid = self.short("Quiet one", days=4)
        rejects.sweep()
        self.assertEqual((rejects.lessons("cut"), rejects.lessons("edit"), ideas.taste_block()), ("", "", ""))
        row = self.reject(sid, "confusing").get_json()["rows"][sid]
        self.assertEqual((row["auto"], row["reasons"], self.stage(sid)), (True, ["confusing"], "rejected"))
        self.assertIn("Quiet one", rejects.lessons("cut"))

    def test_each_reason_reaches_the_step_that_can_fix_it(self):
        self.reject(self.short("Cut one"), "bad_cut")
        self.reject(self.short("Card one"), "graphics", note="cards cover my face")
        self.reject(self.short("Old one"), "old_news")
        self.short("Good one", stage="scheduled")
        by_cut, by_edit = rejects.lessons("cut"), rejects.lessons("edit")
        self.assertEqual([t in by_cut for t in ("Cut one", "Card one", "Old one", "Good one")], [True, False, False, True])
        self.assertEqual([t in by_edit for t in ("Cut one", "Card one", "Old one", "Good one")], [False, True, False, True])
        self.assertIn("1 jumps", by_cut)
        self.assertIn("cards cover my face", by_edit)
        self.assertIn("4 graphics, layout presenter_cutout", by_edit)

    def test_words_without_a_reason_reach_both(self):
        self.reject(self.short("Odd one"), note="drags on")
        self.assertIn("drags on", rejects.lessons("cut"))
        self.assertIn("drags on", rejects.lessons("edit"))

    def test_a_weak_moment_no_longer_counts_as_an_idea_he_liked(self):
        weak, clumsy = self.short("Weak one", stage="idea"), self.short("Clumsy one", stage="idea")
        with with_db() as conn:
            for sid, title in ((weak, "Weak one"), (clumsy, "Clumsy one")):
                conn.execute("INSERT INTO short_answers (short_id, yes, title, take, answered_at) VALUES (?, 1, ?, 'x', 1)", (sid, title))
                conn.execute("UPDATE short_jobs SET lifecycle_stage = 'active' WHERE id = ?", (sid,))
            conn.commit()
        self.reject(weak, "boring")
        self.reject(clumsy, "graphics")
        yes, no = ideas.taste_block().split("HE SAID NO TO:")
        self.assertEqual(("Weak one" in yes, "Clumsy one" in yes, "Weak one" in no, "Clumsy one" in no), (False, True, True, False))
        self.assertIn("Not interesting enough", no)

    def test_the_prompts_carry_them_and_stay_the_same_without(self):
        said = [{"start": 0, "end": 5, "text": "Made up line.", "me": True, "found": True, "words": []}]
        plain = live.prompt_for(said, ["A"]), cut.prompt_for({"title": "T"}, said, [], [])
        self.assertTrue(all("REJECTED" not in p and "{lessons}" not in p for p in plain))
        self.reject(self.short("Cut one"), "bad_cut", "graphics")
        told = rejects.lessons("cut")
        self.assertIn(told, live.prompt_for(said, ["A"], lessons=told))
        self.assertIn(told, cut.prompt_for({"title": "T"}, said, [], [], lessons=told))
        kw = {"ticker": "ABC", "title": "T", "total_dur": 60, "timed_transcript": "x"}
        self.assertNotIn("REJECTED", sdir._build_shorts_director_prompt(**kw))
        self.assertIn(rejects.lessons("edit"), sdir._build_shorts_director_prompt(**kw, lessons=rejects.lessons("edit")))

    def test_the_cutting_ai_really_gets_them(self):
        self.reject(self.short("Cut one"), "bad_cut")
        asked = []

        def asker(prompt):
            asked.append(prompt)
            raise RuntimeError("limit")
        words = [{"word": f"word{i}.", "start": i, "end": i + 0.9} for i in range(100)]
        job = sh.get_short_job(self.short("New one", kind="roughcut"))
        with mock.patch.object(sdir, "_load_source_words_and_kept_spans", return_value=(words, [(0, 100)])):
            cut.rewrite(job, asker=asker, examples=[])
        self.assertIn("Cut one", asked[0])

    def test_many_stay_short(self):
        for n in range(30):
            self.reject(self.short(f"Short {n} " + "x" * 90, hook_line="w " * 200, closing_line="w " * 200), *rejects.REASONS, note="n" * 300)
        for step in rejects.STEPS:
            self.assertLess(len(rejects.lessons(step)), 3800)

    def test_the_share(self):
        self.assertEqual(self.view()["share"]["of"], 0)
        for _ in range(3):
            self.short(stage="posted")
            self.reject(self.short(), "look")
        self.short(stage="posted", kind="edited_short")  # his own work says nothing about ClipCutter's
        self.short()
        share = self.view()["share"]
        self.assertEqual((share["of"], share["yes"], share["before"]), (6, 3, None))
        self.assertEqual(share["why"], [{"reason": "Framing or layout is off", "times": 3}])

    def put(self, sid, **fields):
        res = self.web.put(f"/api/shorts/jobs/{sid}", json=fields)
        return res.get_json().get("job") or res.status_code

    def test_the_day_he_marks_it_as_posted_is_kept(self):
        sid = self.short(stage="scheduled")
        day = self.put(sid, lifecycle_stage="posted", posted_yt=1, posted_ig=1, posted_tt=1)["posted_at"]
        self.assertRegex(day, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertEqual(self.put(sid, posted_at="2026-11-30 17:00:00")["posted_at"], "2026-11-30 17:00:00")
        self.assertEqual(self.put(sid, lifecycle_stage="posted", posted_x=1)["posted_at"], "2026-11-30 17:00:00")  # still the same post
        self.assertEqual(self.put(sid, title="New title")["posted_at"], "2026-11-30 17:00:00")
        self.assertEqual(self.put(sid, lifecycle_stage="scheduled")["posted_at"], "")
        self.assertEqual(self.put(sid, lifecycle_stage="posted", posted_at="2026-11-30 17:00:00")["posted_at"], "2026-11-30 17:00:00")  # undo
        self.assertEqual(self.put(sid, posted_at="last week"), 400)

    def test_a_list_that_is_cut_off_still_counts_every_month(self):
        for month in ("2026-10", "2026-11", "2026-11"):
            self.put(self.short(stage="scheduled"), lifecycle_stage="posted", posted_at=f"{month}-15 12:00:00")
        res = self.web.get("/api/shorts/jobs?limit=1").get_json()
        listed = [j["posted_at"][:7] for j in res["jobs"]]
        self.assertEqual(sorted(listed + [m for m, n in res["older_posted"].items() for _ in range(n)]), ["2026-10", "2026-11", "2026-11"])
        self.assertEqual(self.web.get("/api/shorts/jobs?limit=300").get_json()["older_posted"], {})

    def test_posted_before_the_day_was_kept(self):
        sid = self.short(stage="posted", days=6)
        cc_db.init_db()
        job = sh.get_short_job(sid)
        self.assertEqual(job["posted_at"], job["updated_at"])

    def test_a_deleted_one_is_still_remembered(self):
        sid = self.short("Gone one")
        self.reject(sid, "confusing")
        sh.delete_short_job(sid)
        self.assertIn("Gone one", rejects.lessons("cut"))

    def test_another_short_may_make_a_rejected_ones_point(self):
        self.reject(self.short("Dropped one", kind="roughcut"), "bad_cut")
        self.assertEqual(cut._others(sh.get_short_job(self.short("Next one", kind="roughcut"))), [])


if __name__ == "__main__":
    unittest.main()
