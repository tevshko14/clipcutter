"""Shorts the picker finds wait for Tevis's yes or no. No AI is called and nothing renders here."""
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_db
import cc_short_ideas as ideas
import cc_shorts as sh
import cc_shorts_director as sdir
import cc_tidy
import clipcutter as cc

BASE = "http://127.0.0.1:5557"


class ShortIdeas(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", root / "clipcutter.db"))
        cc_db.init_db()
        sh._MINE_TASKS.clear()
        self.direct = self.enterContext(patch.object(sdir, "direct_short_job", return_value={"ok": True, "engine": "Gemini"}))
        self.render = self.enterContext(patch.object(sh, "start_render_short_job"))
        self.web = cc.app.test_client()

    def idea(self, title="Margins", stage="idea", start=10.0, source="c1", **spec):
        spec = {"source_video": "/x/show.mp4", "segments": [{"start": start, "end": start + 40}], "take_summary": f"{title} matter", **spec}
        return sh.create_short_job(source_kind="clip", source_id=source, title=title, ticker="NVDA", spec=spec, lifecycle_stage=stage)["id"]

    def say(self, sid, **body):
        return self.web.post(f"/api/shorts/ideas/{sid}", json=body, base_url=BASE, headers={"Origin": BASE})

    def get(self, url):
        return self.web.get(url, base_url=BASE).get_json()

    def finish(self, task_id):
        for _ in range(200):
            task = sh.get_mine_shorts_task(task_id)
            if task["status"] != "running":
                return task
            time.sleep(0.01)
        self.fail("still running")

    def mine(self, starts=(100,)):
        """A real search with the AI's two answers faked."""
        units = [{"start": 10.0 * i, "end": 10.0 * i + 9, "text": f"Nvidia sentence number {i} is about margins.", "keep": True} for i in range(60)]
        words = [{"word": w, "start": u["start"] + n, "end": u["start"] + n + 0.8} for u in units for n, w in enumerate(u["text"].split())]
        found = {"shorts": [{"title": f"Take {s}", "ticker": "NVDA", "score": 90, "take_summary": "x", "hook_ids": [s // 10], "body_ids": list(range(s // 10 + 1, s // 10 + 6))} for s in starts]}
        self.prompts = []
        with patch.object(sh, "_call_short_miner_llm", side_effect=lambda p, **_: (self.prompts.append(p), (found, "fake"))[1]):
            return sh.mine_shorts_from_units(source_kind="clip", source_id="c1", source_video="/x/show.mp4", units=units, all_words=words, ticker="NVDA")

    def test_a_search_only_leaves_ideas(self):
        with patch.object(sh, "mine_shorts_from_clip", side_effect=lambda *a, **k: self.mine((100, 300))):
            task = self.finish(sh.start_mine_shorts_task("clip", "c1")["task_id"])
        self.assertEqual((task["status"], len(task["result"]["jobs"])), ("done", 2), task)
        self.direct.assert_not_called()
        self.render.assert_not_called()
        self.assertEqual(self.get("/api/shorts/jobs")["jobs"], [])
        self.assertEqual(self.get("/api/shorts/ideas?count=1")["waiting"], 2)
        self.assertEqual({i["title"] for i in self.get("/api/shorts/ideas")["ideas"]}, {"Take 100", "Take 300"})

    def test_yes_edits_then_renders_once(self):
        sid = self.idea()
        res = self.say(sid, answer="yes").get_json()
        self.assertEqual(self.finish(res["task_id"])["status"], "done")
        self.assertEqual(self.say(sid, answer="yes").status_code, 409)
        self.direct.assert_called_once_with(sid, auto_apply_layout=True, tighten_script=True, motion_density="high", director="v1")
        self.render.assert_called_once_with(sid, also_export_fcpxml=True)
        self.assertEqual([(j["id"], j["lifecycle_stage"]) for j in self.get("/api/shorts/jobs")["jobs"]], [(sid, "active")])

    def test_a_layout_he_chose_is_kept(self):
        sid = self.idea(layout_chosen=True)
        self.finish(self.say(sid, answer="yes").get_json()["task_id"])
        self.assertFalse(self.direct.call_args.kwargs["auto_apply_layout"])

    def test_no_render_when_the_ai_edit_did_not_happen(self):
        for failure in ({"side_effect": RuntimeError("limit reached")}, {"return_value": {"ok": True, "engine": "heuristic-director"}}):
            self.direct.configure_mock(**{"side_effect": None, **failure})
            sid = self.idea()
            self.assertEqual(self.finish(self.say(sid, answer="yes").get_json()["task_id"])["status"], "error")
            job = sh.get_short_job(sid)
            self.assertEqual((job["status"], job["lifecycle_stage"]), ("error", "active"))
            self.assertIn("run the AI Producer again", job["error_text"])
        self.render.assert_not_called()

    def test_no_keeps_the_reason_even_after_a_delete(self):
        sid = self.idea("Weekend chat")
        self.assertEqual(self.say(sid, answer="no", reason="made_up").status_code, 400)
        self.say(sid, answer="no", reason="boring", note="nobody\ncares")
        passed = self.get("/api/shorts/ideas?stage=passed")["ideas"]
        self.assertEqual([(i["reason"], i["note"]) for i in passed], [("Not interesting enough", "nobody cares")])
        self.assertEqual(self.get("/api/shorts/jobs")["jobs"], [])
        sh.delete_short_job(sid)
        self.assertIn('"Weekend chat": Weekend chat matter WHY NOT: Not interesting enough. He wrote: nobody cares', ideas.taste_block())
        self.direct.assert_not_called()

    def test_undo_brings_it_back_and_forgets_the_no(self):
        sid = self.idea()
        self.say(sid, answer="no", reason="boring")
        self.assertEqual(self.say(sid, answer="undo").status_code, 200)
        self.assertEqual(self.get("/api/shorts/ideas")["ideas"][0]["id"], sid)
        self.assertEqual(ideas.taste_block(), "")
        self.assertEqual(self.say(sid, answer="undo").status_code, 409)

    def test_his_answers_reach_both_ai_steps(self):
        self.mine()
        self.assertTrue(self.prompts and all("TEVIS'S OWN ANSWERS" not in p for p in self.prompts))
        self.idea("Published one", stage="posted")
        self.idea("Approved one", stage="scheduled")
        self.say(self.idea("Bad one", start=5000), answer="no", reason="no_take")
        self.mine((400,))
        self.assertEqual(len(self.prompts), 2)
        for prompt in self.prompts:
            yes, no = prompt.split("HE SAID NO TO:")
            self.assertRegex(yes, "Published one.*he published this one")
            self.assertRegex(yes, "Approved one.*he approved the finished Short")
            self.assertIn("Bad one", no)

    def test_many_answers_stay_short(self):
        for n in range(60):
            self.say(self.idea(f"Idea {n}", take_summary="word " * 80), answer="no", note="n" * 300)
        self.assertLess(len(ideas.taste_block()), 5500)
        self.assertIn("Idea 59", ideas.taste_block())

    def test_a_second_search_skips_what_he_has_seen(self):
        first = self.mine((100, 300))["jobs"]
        self.say(first[0]["id"], answer="no")
        again = self.mine((100, 300))
        self.assertEqual((again["count"], again["already_seen"]), (0, 2))
        self.assertEqual(self.mine((100, 450))["count"], 1)

    def test_short_pauses_do_not_break_up_the_preview(self):
        self.idea(segments=[{"start": 1, "end": 5}, {"start": 5.2, "end": 9}, {"start": 20, "end": 22}])
        self.assertEqual(self.get("/api/shorts/ideas")["ideas"][0]["segments"], [{"start": 1, "end": 9}, {"start": 20, "end": 22}])

    def test_a_no_does_not_hold_on_to_the_download(self):
        with cc_db.with_db() as conn:
            conn.execute("INSERT INTO sessions (id, youtube_url) VALUES ('s', '')")
            conn.execute("INSERT INTO clips (id, session_id, note, start_seconds, posted, raw_file) VALUES ('c1', 's', 'n', 0, 1, '/x/show.mp4')")
            conn.commit()
        sid = self.idea()
        self.assertNotIn(("clip", "c1"), cc_tidy.published())
        self.say(sid, answer="no")
        self.assertIn(("clip", "c1"), cc_tidy.published())


if __name__ == "__main__":
    unittest.main()
