"""The bar to clear, your slice, and the receipt."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cc_director_v2 as d2
import cc_factlock as fl
import cc_motion as mot
import cc_motion_registry as reg
import cc_receipts as rc
import cc_short_video as sv
import cc_shorts_director as sd
import cc_speech_sync as ss
from tests.test_speech_sync import cue, units, when

BEAT = ["Wall Street expected $33.2 billion in revenue for the quarter.", "NVIDIA reported $35.1 billion and the stock still fell.", "That tells you a lot."]
SHARES = ["A year ago there were 205 million shares.", "Today there are 250 million shares outstanding.", "So your piece got smaller."]
BAR = {"title": "Ahead", "label": "Q3 revenue", "expected": "$33.2B", "actual": "$35.1B", "expectedLabel": "Wall Street expected", "actualLabel": "Reported"}
SLICE = {"title": "Smaller", "sharesBefore": "205M", "sharesAfter": "250M", "direction": "more"}


class Facts(unittest.TestCase):
    def check(self, template, props, lines):
        U = units(lines)
        return fl.check_cue(cue(template, props, U), fl.Evidence([u for u in U if u["keep"]], "", ""))

    def test_figures_he_said_pass_and_others_do_not(self):
        self.assertEqual(self.check("beat_bar", BAR, BEAT)["verdict"], "verified")
        self.assertEqual(self.check("company_slice", SLICE, SHARES)["verdict"], "verified")
        self.assertTrue(fl.needs_fixing(self.check("beat_bar", {**BAR, "expected": "$31B"}, BEAT)))
        self.assertTrue(fl.needs_fixing(self.check("company_slice", {**SLICE, "sharesAfter": "290M"}, SHARES)))

    def test_shapes_that_would_mislead(self):
        for bad in ({"expected": "$2B", "actual": "3%"}, {"expected": "-$0.10", "actual": "$0.02"}, {"expected": "$1M", "actual": "$35B"}):
            for t in ("beat_bar", "short_beat_bar"):
                self.assertNotEqual(fl.chart_problem(t, bad), "", bad)
        for bad in ({**SLICE, "direction": "fewer"}, {**SLICE, "change": "40%"}, {"sharesBefore": "205M"}, {}):
            for t in ("company_slice", "short_company_slice"):
                self.assertNotEqual(fl.missing_data(t, bad) or fl.chart_problem(t, bad), "", bad)
        self.assertEqual(fl.chart_problem("company_slice", {"change": "4%", "direction": "fewer"}), "")
        self.assertEqual(fl.chart_problem("beat_bar", {"expected": "$950M", "actual": "$1.4B"}), "")


class Timing(unittest.TestCase):
    def sync(self, template, props, lines):
        U = units(lines)
        c = cue(template, props, U)
        ss.sync([c], U)
        return c["props"].get("speech"), U

    def test_each_part_arrives_as_he_says_it(self):
        at, U = self.sync("beat_bar", BAR, BEAT)
        self.assertAlmostEqual(at["expected"], when(U, "Wall", "$33.2") - 0.2, delta=0.05)
        self.assertAlmostEqual(at["actual"], when(U, "NVIDIA", "$35.1") - 0.2, delta=0.05)
        at, U = self.sync("company_slice", SLICE, SHARES)
        self.assertAlmostEqual(at["after"], when(U, "Today", "250") - 0.2, delta=0.05)

    def test_the_line_is_up_before_the_bar_even_when_he_says_it_second(self):
        at, _ = self.sync("beat_bar", BAR, ["NVIDIA did $35.1 billion against $33.2 billion expected.", "Good quarter for them overall I would say."])
        self.assertLess(at["expected"] + 0.9, at["actual"])


class Lists(unittest.TestCase):
    def test_the_planners_know_two_of_them_and_never_make_up_a_receipt(self):
        prompt = mot.build_director_prompt(units(BEAT))
        for t in ("beat_bar", "company_slice"):
            self.assertIn(f'"{t}" (', prompt)
            self.assertIn(f"- {t}: ", d2._DESIGNS)
            self.assertEqual(set(reg.TEMPLATE_BY_ID[t]["sample_props"]), d2._FIELDS[t])
            self.assertEqual(fl.missing_data(t, reg.TEMPLATE_BY_ID[t]["sample_props"]) or fl.chart_problem(t, reg.TEMPLATE_BY_ID[t]["sample_props"]), "")
        self.assertNotIn("call_receipt", prompt + d2._DESIGNS)
        self.assertNotIn("call_receipt", d2._FIELDS)

    def test_the_drawing_side_has_every_design(self):
        long, short = ((ROOT / "motion_engine/src" / f).read_text() for f in ("cleanDesigns.tsx", "CleanShorts.tsx"))
        only = long[long.index("CLEAN_ONLY ="):]
        for t in ("beat_bar", "company_slice", "call_receipt"):
            self.assertIn(f"  {t}: Clean", long)
            self.assertIn(f"'{t}'", only)
        for t in ("short_beat_bar", "short_company_slice"):
            self.assertIn(f"  {t}: Short", short)
            self.assertIn(t, sv.VALID_SHORT_TEMPLATES & sv.CLEAN_SHORT_TEMPLATES)
            self.assertIn(f"`{t}`", Path(sd.__file__).read_text())
            self.assertTrue(sv.nothing_to_show({"template": t, "props": {}}))


class Receipts(unittest.TestCase):
    def setUp(self):
        days = [(f"2026-12-{d:02d}", float(100 + 2 * i)) for i, d in enumerate((1, 2, 3, 4, 7, 8, 9))]
        p = mock.patch.object(rc, "daily", return_value={"name": "Nebius Group", "currency": "USD", "days": days})
        p.start()
        self.addCleanup(p.stop)
        line = lambda uid, text, keep=True: {"uid": uid, "start": 10.0 * uid, "end": 10.0 * uid + 5, "keep": keep, "text": text}
        self.job = {"id": "j1", "video_filename": "769 - nbis.mp4", "video_path": str(Path.home() / "Downloads/x.mp4"), "cfr_path": "", "created_at": "2026-12-06 10:00:00", "units": [
            line(1, "I think Nebius is undervalued and"), line(2, "I'm adding shares at $76 ,000 of revenue."), line(3, "I sold all of my Nebius shares today.", keep=False),
            line(4, "The weather was nice over the whole weekend."), line(5, "Subscribe.")]}

    def test_whole_sentences_he_kept_with_the_move_since(self):
        found = rc.search("$nbis".lstrip("$"), jobs=[self.job])
        self.assertEqual([f["quote"] for f in found], ["I think Nebius is undervalued and I'm adding shares at $76,000 of revenue."])
        self.assertEqual((found[0]["date"], found[0]["since"]), ("2026-12-06", round((112 / 106 - 1) * 100, 1)))
        self.assertEqual(rc.search("nbis", "weather weekend", jobs=[self.job])[0]["uid"], 4)
        self.assertEqual(rc.search("SOFI", jobs=[self.job]), [])

    def test_a_weekend_call_starts_at_the_last_close_and_a_new_one_waits(self):
        p = rc.since("NBIS", "2026-12-06")
        self.assertEqual((p["pricePoints"], p["priceDates"][0]), ([106.0, 108.0, 110.0, 112.0], "2026-12-06"))
        self.assertIsNone(rc.since("NBIS", "2026-12-09"))
        self.assertIsNone(rc.since("NBIS", "2020-01-01"))

    def test_it_never_opens_a_protected_folder_by_itself(self):
        with mock.patch.object(rc, "_jobs", return_value=[self.job]), mock.patch.object(rc, "cut_clip", side_effect=PermissionError("no")) as cut:
            r = rc.use("NBIS", "j1", 1)
            self.assertEqual((r["clip"], cut.called), ("pick", False))
            r = rc.use("NBIS", "j1", 1, "/picked.mp4")  # he chose it, and macOS still said no
            self.assertIn("couldn't be opened", r["clip"])
            cut.side_effect = OSError("nothing at that time in the video")
            self.assertIn("isn't in the video you chose", rc.use("NBIS", "j1", 1, "/picked.mp4")["clip"])
            self.assertEqual((r["props"]["companyName"], r["props"]["saidOn"]), ("Nebius", "2026-12-06"))
            with self.assertRaises(ValueError):
                rc.use("NBIS", "j1", 3)

    def test_the_clip_is_small_silent_and_copied_for_drawing(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rc, "CLIPS", Path(d) / "c"):
            src = Path(d) / "v.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=1280x720:d=3", "-f", "lavfi", "-i", "sine=d=3", "-pix_fmt", "yuv420p", str(src)], check=True)
            clip = rc.cut_clip(str(src), 1.0)
            info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", clip], capture_output=True, text=True).stdout)["streams"]
            self.assertEqual([(s["codec_type"], s["width"], s["height"]) for s in info], [("video", 960, 540)])
            with self.assertRaises(OSError):
                rc.cut_clip(str(src), 60.0)
            c = {"id": "m1", "template": "call_receipt", "props": {"ticker": "NBIS", "pricePoints": [1, 2], "clipPath": clip}}
            props, copy = mot._stage_cue_media(c, Path(d), "x")
            self.assertTrue(copy.is_file())
            self.assertTrue(props["clipStageFile"].endswith(".mp4"))
            with self.assertRaises(FileNotFoundError):
                mot._stage_cue_media({**c, "props": {"ticker": "NBIS"}}, Path(d), "x")

    def test_the_routes(self):
        import clipcutter as cc
        http = cc.app.test_client()
        get = lambda url: http.get(url, base_url="http://127.0.0.1:5557")
        self.assertEqual(get("/api/receipts").status_code, 400)
        with mock.patch.object(rc, "_jobs", return_value=[self.job]):
            self.assertEqual(len(get("/api/receipts?ticker=NBIS").get_json()["lines"]), 1)
            post = lambda url, body: http.post(url, json=body, base_url="http://127.0.0.1:5557", headers={"Origin": "http://127.0.0.1:5557"})
            self.assertEqual(post("/api/receipts/use", {"ticker": "NBIS", "job_id": "j1", "uid": 1}).get_json()["clip"], "pick")
            self.assertEqual(post("/api/receipts/use", {"ticker": "NBIS", "job_id": "nope", "uid": 1}).status_code, 400)
        self.assertEqual(post("/api/motion/custom/ai-fill", {"template": "call_receipt", "prompt": "NVDA call"}).status_code, 400)  # AI can't write his quote
        self.assertEqual(post("/api/receipts/prices", {"ticker": "NBIS", "date": "2026-12-03"}).get_json()["pricePoints"][0], 104.0)
        self.assertEqual(post("/api/receipts/prices", {"ticker": "NBIS", "date": "yesterday"}).status_code, 404)
        self.assertEqual(get("/api/receipts/clip/..%2Fclipcutter.db").status_code, 404)


if __name__ == "__main__":
    unittest.main()
