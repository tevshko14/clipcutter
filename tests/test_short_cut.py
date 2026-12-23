"""A Short from a long video is written the way he cuts his own. The AI's answers are made up here."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_changelog
import cc_db
import cc_live_shorts as live
import cc_short_cut as cut
import cc_short_ideas as ideas
import cc_shorts as sh
import cc_shorts_director as sdir

STORY = ["Today I want to break down Micron for all of you watching.", "Micron is selling off by five percent this morning.", "There are arguments on both sides of this one.",
         "Let me first talk about something else entirely today.", "They reported sixty three billion dollars in quarterly revenue.", "Wall Street was only expecting around sixty billion dollars.",
         "Margins came in at a record eighty seven percent.", "That is a very strong number for any chip company.", "The buyback is another fifty billion dollars from here.",
         "I think the market is wrong to sell this company."]


def video(lines=STORY, secs=8.0, pause=0.5):
    """Units as in a rough cut: `secs` per line, a word every so often."""
    units, t = [], 10.0
    for text in lines:
        said = text.split()
        step = secs / len(said)
        words = [{"word": w, "start": round(t + k * step, 3), "end": round(t + (k + 0.8) * step, 3)} for k, w in enumerate(said)]
        units.append({"uid": str(len(units)), "start": t, "end": words[-1]["end"], "text": text, "keep": True, "words": words})
        t = words[-1]["end"] + pause
    return units


class ShortCut(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(cc_db, "DB_PATH", self.root / "clipcutter.db"))
        cc_db.init_db()
        self.asked = []

    def job(self, units=None, kind="roughcut", stage="idea", **spec):
        units = units or video()
        whole = {"start_frame": 0, "src_start": units[0]["start"] - 0.1, "src_end": units[-1]["end"] + 0.2}
        with cc_db.with_db() as c:
            c.execute("INSERT OR REPLACE INTO roughcut_jobs (id, video_path, video_filename, status, analysis_json, timeline_json) VALUES ('r1','/x/v.mp4','v.mp4','ready',?,?)",
                      (json.dumps({"units": units}), json.dumps({"clips": [whole]})))
            c.commit()
        spec = {"source_video": "/x/v.mp4", "segments": [{"start": units[4]["start"], "end": units[6]["end"]}], "take_summary": "The market is wrong", **spec}
        return sh.create_short_job(source_kind=kind, source_id="r1", title="Micron", ticker="MU", spec=spec, lifecycle_stage=stage)

    def says(self, *answers):
        """An AI that gives these line numbers, one list per question."""
        left = list(answers)

        def ask(prompt):
            self.asked.append(prompt)
            pick = left.pop(0)
            if isinstance(pick, Exception):
                raise pick
            return {"title": "x", "take": "He'd hold", "cut": [p if isinstance(p, dict) else {"line": p, "say": STORY[p]} for p in pick]}, "fake"
        return ask

    def text(self, new):
        return " ".join(w["word"] for w in new["words"])

    def test_the_story_comes_from_all_over_the_video(self):
        new = cut.rewrite(self.job(), self.says([1, 4, 5, 6, 7, 8, 9]), [])
        self.assertEqual(self.text(new), " ".join(STORY[i] for i in (1, 4, 5, 6, 7, 8, 9)))
        self.assertEqual((new["keep_full_cut"], new["take_summary"], len(self.asked)), (True, "He'd hold", 1))
        self.assertEqual(len(new["segments"]), 2)  # one jump, and every pause between the other sentences still there
        self.assertGreater(new["words"][-1]["start"], new["words"][0]["start"] + 50)

    def test_his_order_is_kept(self):
        new = cut.rewrite(self.job(), self.says([1, 6, 7, 8, 4, 5, 9]), [])
        self.assertTrue(self.text(new).startswith(STORY[1] + " " + STORY[6]))
        self.assertTrue(self.text(new).endswith(STORY[5] + " " + STORY[9]))

    def test_words_he_never_said_are_not_used(self):
        new = cut.rewrite(self.job(), self.says([1, {"line": 3, "say": "Buy the stock right now at any price"}, 4, 5, 6, 7, 8, 9]), [])
        self.assertNotIn("Buy", self.text(new))

    def test_a_problem_is_sent_back_once(self):
        new = cut.rewrite(self.job(), self.says([0, 1, 4, 5, 6, 7, 8, 9], [1, 4, 5, 6, 7, 8, 9]), [])
        self.assertEqual(len(self.asked), 2)
        self.assertIn("about the long video", self.asked[1])
        self.assertTrue(self.text(new).startswith("Micron is selling"))

    def test_the_found_cut_stays_when_the_ai_cannot_help(self):
        for answers in ((RuntimeError("usage limit"),), ([1], [1]), ([], [])):
            new = cut.rewrite(self.job(), self.says(*answers), [])
            self.assertEqual(self.text(new), " ".join(STORY[4:7]))
            self.assertEqual(len(new["segments"]), 1)

    def test_only_for_long_videos_not_yet_cut_his_way(self):
        self.assertIsNone(cut.rewrite(self.job(kind="clip"), self.says(), []))
        self.assertIsNone(cut.rewrite(self.job(keep_full_cut=True), self.says(), []))

    def test_what_a_viewer_trips_over(self):
        said = cut.video_lines([w for u in video() for w in u["words"]], [])
        at = lambda *n: [{"start": said[i]["start"] - 0.05, "end": said[i]["end"] + 0.05} for i in n]
        self.assertEqual(cut.problems(at(1, 4, 5, 6, 7, 8, 9), said), [])
        self.assertIn("points at something", " ".join(cut.problems(at(4, 5, 6, 7, 8, 9, 1), said)))
        self.assertIn("only", " ".join(cut.problems(at(1, 9), said)))
        half = [*at(1, 4, 5, 6, 7, 8), {"start": said[9]["start"], "end": said[9]["start"] + 4}]
        self.assertIn("middle of a sentence", " ".join(cut.problems(half, said)))
        self.assertIn("breaks a sentence", " ".join(cut.problems([*half, *at(3)], said)))

    def test_a_new_thought_after_a_comma_is_fine(self):
        lines = [*STORY[:6], "Margins came in at a record eighty seven percent,", "and the rest was in line.", "But Wall Street wanted even more than that.", "Which is what I think about the whole thing."]
        said = cut.video_lines([w for u in video(lines) for w in u["words"]], [])
        at = lambda *n: [{"start": said[i]["start"] - 0.05, "end": said[i]["end"] + 0.05} for i in n]
        whole = [l["text"] for l in said]
        margins, wall, which = (next(i for i, t in enumerate(whole) if w in t) for w in ("Margins", "But Wall", "Which is"))
        self.assertNotIn("breaks", " ".join(cut.problems(at(1, margins, wall), said)))
        self.assertIn("breaks", " ".join(cut.problems(at(1, margins, which), said)))

    def test_a_patchwork_is_sent_back(self):
        said = cut.video_lines([w for u in video(STORY * 6) for w in u["words"]], [])
        spread = [{"start": said[i]["start"] - 0.05, "end": said[i]["end"] + 0.05} for i in range(1, 60, 9)]
        self.assertEqual(cut.passages(spread), 7)
        self.assertIn("7 different places", " ".join(cut.problems(spread, said)))
        self.assertEqual(cut.passages([{"start": 10, "end": 40}, {"start": 41, "end": 60}, {"start": 200, "end": 230}, {"start": 90, "end": 99}]), 3)

    def test_the_prompt_shows_the_moment_the_others_and_his_own_cuts(self):
        self.job(title="ignored")
        other = sh.create_short_job(source_kind="roughcut", source_id="r1", title="The buyback", ticker="MU", spec={"take_summary": "It supports the stock"}, lifecycle_stage="active")
        cut.rewrite(self.job(), self.says([1, 4, 5, 6, 7, 8, 9]), ["MY OWN CUT"])
        self.assertTrue(other)
        for part in ("[5]* 00:52 (", "[1] 00:18 (", "The buyback: It supports the stock", "MY OWN CUT"):
            self.assertIn(part, self.asked[0])

    def test_a_very_long_video_is_read_around_the_moment(self):
        said = cut.video_lines([w for u in video(STORY * 120) for w in u["words"]], [{"start": 4000, "end": 4040}])
        self.assertLessEqual(sum(len(l["text"]) for l in said), cut.MOST_CHARS)
        self.assertTrue(any(l["found"] for l in said))

    def test_rough_cut_pauses_come_from_its_own_timeline(self):
        row = {"timeline_json": json.dumps({"clips": [{"start_frame": 0, "src_start": 1.0, "src_end": 9.0}]}),
               "analysis_json": json.dumps({"units": [{"start": 1.2, "end": 4.0, "keep": True}, {"start": 4.6, "end": 8.8, "keep": True}]})}
        self.assertEqual(sdir.extract_kept_timeline_spans(row), [(1.0, 9.0)])

    def test_a_yes_cuts_it_his_way_and_uses_his_pace(self):
        job = self.job()
        ask = self.says([1, 4, 5, 6, 7, 8, 9])
        with patch.object(live, "ask", ask), patch.object(live, "past_cuts", return_value=[]), patch.object(ideas, "usual_look", return_value={"motion_density": "every_stat"}), \
                patch.object(sdir, "direct_short_job", return_value={"ok": True, "engine": "fake"}) as direct, patch.object(sh, "start_render_short_job") as render:
            tid = ideas.make(job["id"])
            for _ in range(500):
                if sh.get_mine_shorts_task(tid)["status"] != "running":
                    break
                __import__("time").sleep(0.01)
        self.assertEqual((direct.call_args.kwargs["tighten_script"], direct.call_args.kwargs["motion_density"]), (False, "every_stat"))
        self.assertTrue(render.called)
        self.assertTrue(sh.get_short_job(job["id"])["spec"]["hook_line"].startswith("Micron is selling"))

    def test_a_crash_while_writing_never_stops_the_short(self):
        job = self.job()
        with patch.object(cut, "rewrite", side_effect=KeyError("x")):
            self.assertEqual(ideas.cut_his_way(job, {})["id"], job["id"])

    def test_change_log(self):
        self.assertIn("6.17.0", [r["version"] for r in cc_changelog.RELEASES])
