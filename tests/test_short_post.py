"""What happens when Tevis approves a finished Short: the file, the texts, the posts for X, and the ticks."""

import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cc_live_shorts as live
import cc_short_post as post
import cc_title_lab as tlab
import cc_shorts as sh
import clipcutter as cc

PACK = {
    "youtube_shorts": {"titles": [{"title": "BMNR Has a 5% Problem"}], "description": "About it.", "pinned_comment": "Which one?", "tags": ["BMNR"]},
    "instagram_reels": {"caption": "IG words", "hashtags": ["#BMNR"], "cover_headline": "5% PROBLEM"},
    "tiktok": {"caption": "TT words", "hashtags": ["#BMNR"], "cover_headline": "5% PROBLEM", "search_keywords": ["bmnr"]},
    "cover_brief": {"kicker": "BMNR", "headline": "5% PROBLEM", "sentiment": "neutral"},
}
POSTS = {"take": "They spent $971K on this.", "question": "What comes after 5%?"}
WORDS = "They spent 971K on buybacks and they are close to 5% of all ETH".split()


class PostTests(unittest.TestCase):
    def setUp(self):
        cc.init_db()
        cc.app.config["TESTING"] = True
        self.http = cc.app.test_client()
        sh.POSTING.clear()
        self.film = Path.home() / "ClipCutter_Shorts" / "BMNR_test_1234.mp4"
        self.film.parent.mkdir(exist_ok=True)
        self.film.write_bytes(b"film")
        self.copy = Path.home() / "Downloads" / self.film.name
        self.copy.unlink(missing_ok=True)
        self.asked = []
        self.answer = lambda prompt: PACK if "youtube_shorts" in prompt else POSTS
        p = mock.patch.object(live, "plan_json", side_effect=self.plan)
        p.start()
        self.addCleanup(p.stop)
        for name in ("_call_gemini_json", "_call_anthropic_api_json", "_call_openai_api_json", "_call_codex_cli_json"):
            q = mock.patch.object(tlab, name, side_effect=AssertionError("a paid key was used"))
            q.start()
            self.addCleanup(q.stop)

    def plan(self, prompt, schema, timeout_sec=180):
        self.asked.append(prompt)
        return self.answer(prompt), "Claude"

    def short(self, **more):
        job = sh.create_short_job(source_kind="companion", source_id="x", ticker="BMNR", title="BMNR or ETH",
                                  spec={"words": [{"word": w, "start": i, "end": i + 1} for i, w in enumerate(WORDS)]})
        return sh.update_short_job(job["id"], **{"status": "ready", "output_mp4_path": str(self.film), **more})

    def send(self, method, path, **body):
        r = self.http.open(f"/api/shorts/jobs/{path}", method=method, json=body)
        return r.status_code, r.get_json()

    def settle(self, sid):
        for _ in range(200):
            if ((sh.POSTING.get(sid) or {}).get("texts") or {}).get("state") != "writing":
                return sh.get_short_job(sid)
            time.sleep(0.02)
        self.fail("still writing")

    def test_yes_approves_saves_the_file_and_writes_everything(self):
        sid = self.short()["id"]
        gate = threading.Event()
        self.answer = lambda prompt: gate.wait(5) and (PACK if "youtube_shorts" in prompt else POSTS)
        code, d = self.send("POST", f"{sid}/yes")
        self.assertEqual(code, 200)
        self.assertEqual(d["job"]["lifecycle_stage"], "scheduled")
        self.assertEqual(d["job"]["posting"]["texts"]["state"], "writing")  # he isn't kept waiting for the texts
        self.assertEqual(d["job"]["posting"]["copy"]["name"], self.film.name)
        self.assertEqual(self.copy.read_bytes(), b"film")
        gate.set()
        p = self.settle(sid)["packaging"]
        self.assertEqual(p["youtube_shorts"]["best_title"], "BMNR Has a 5% Problem")
        self.assertEqual([p["x_post"][s]["text"] for s in post.SIDES], list(POSTS.values()))

    def test_texts_already_there_are_not_written_twice(self):
        sid = self.short()["id"]
        self.send("POST", f"{sid}/yes")
        self.settle(sid)
        self.send("PUT", sid, lifecycle_stage="active")
        self.send("POST", f"{sid}/yes")
        self.settle(sid)
        self.assertEqual(len(self.asked), 2)

    def test_a_new_cut_gets_new_texts_but_his_own_words_stay(self):
        sid = self.short()["id"]
        self.send("POST", f"{sid}/yes")
        self.settle(sid)
        self.send("PUT", f"{sid}/x-post", side="take", text="My own words")
        sh.patch_short_job_spec(sid, {"words": [{"word": "Something", "start": 0, "end": 1}, {"word": "else", "start": 1, "end": 2}]})
        self.asked.clear()
        self.send("POST", f"{sid}/yes")
        p = self.settle(sid)["packaging"]
        self.assertEqual(len(self.asked), 1)
        self.assertIn("youtube_shorts", self.asked[0])
        self.assertEqual(p["x_post"]["take"]["text"], "My own words")

    def test_without_his_plan_nothing_paid_is_used_and_he_can_try_again(self):
        sid = self.short()["id"]
        with mock.patch.object(live, "plan_json", side_effect=live.PlanAway("limit")):
            self.assertEqual(self.send("POST", f"{sid}/yes")[0], 200)
            job = self.settle(sid)
        self.assertEqual(job["posting"]["texts"], {"state": "failed", "why": "Your Claude plan can't be used right now."})
        self.assertFalse(job["packaging"].get("youtube_shorts"))  # no made-up stand-in texts
        self.send("POST", f"{sid}/texts")
        job = self.settle(sid)
        self.assertIsNone(job["posting"]["texts"])
        self.assertTrue(job["packaging"]["youtube_shorts"] and job["packaging"]["x_post"])

    def test_no_downloads_folder_access_still_approves(self):
        sid = self.short()["id"]
        with mock.patch.object(post.shutil, "copy2", side_effect=PermissionError("Downloads")):
            code, d = self.send("POST", f"{sid}/yes")
        self.assertEqual((code, d["job"]["lifecycle_stage"], d["job"]["posting"]["copy"]["name"]), (200, "scheduled", ""))
        self.settle(sid)

    def test_a_missing_video_is_not_approved(self):
        sid = self.short(output_mp4_path="/gone.mp4")["id"]
        self.assertEqual(self.send("POST", f"{sid}/yes")[0], 400)
        self.assertEqual(sh.get_short_job(sid)["lifecycle_stage"], "active")
        self.assertEqual(self.send("POST", "sh_nope/yes")[0], 404)

    def test_writing_one_again_follows_his_note_and_leaves_the_other(self):
        sid = self.short()["id"]
        post.write_x(sid)
        self.answer = lambda prompt: {"take": "Shorter now. I own 40 shares."}
        job = post.write_x(sid, "take", "shorter, and say I own 40 shares")
        self.assertIn("shorter, and say I own 40 shares", self.asked[-1])
        self.assertIn(POSTS["take"], self.asked[-1])
        x = job["packaging"]["x_post"]
        self.assertEqual(x["take"], {"text": "Shorter now. I own 40 shares.", "check": []})  # he gave that number himself
        self.assertEqual(x["question"]["text"], POSTS["question"])
        self.assertEqual(self.send("PUT", f"{sid}/x-post", side="other", text="x")[0], 400)

    def test_the_post_is_cleaned_and_odd_numbers_are_pointed_out(self):
        sid = self.short()["id"]
        self.answer = lambda prompt: {"take": "They spent $971K \u2014 out of $4.2B.\n\nOf those two uses, one matters. #BMNR", "question": "Q"}
        x = post.write_x(sid)["packaging"]["x_post"]
        self.assertEqual(x["take"], {"text": "They spent $971K, out of $4.2B.\n\nOf those two uses, one matters.", "check": ["$4.2B"]})

    def test_x_is_a_tick_of_its_own(self):
        sid = self.short(lifecycle_stage="scheduled")["id"]
        job = self.send("PUT", sid, posted_x=1)[1]["job"]
        self.assertEqual((job["posted_x"], job["lifecycle_stage"]), (True, "scheduled"))

    def test_saving_a_description_keeps_the_post_for_x(self):
        sid = self.short()["id"]
        post.write_x(sid)
        job = self.send("PUT", sid, packaging={"youtube_shorts": {"description": "Mine"}, "x_post": {}})[1]["job"]
        self.assertEqual(job["packaging"]["youtube_shorts"]["description"], "Mine")
        self.assertEqual(job["packaging"]["x_post"]["take"]["text"], POSTS["take"])


if __name__ == "__main__":
    unittest.main()
