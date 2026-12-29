"""Faults found in the December 2026 graphics audit: wrong dates, misleading bars, private notes, empty charts, covered face."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cc_motion as mot
import cc_short_video as sv
import cc_shorts_qa as sqa

ROOT = Path(__file__).resolve().parents[1]
WEEKS = ["2025-12-22", "2025-12-29", "2026-06-15", "2026-12-21"]


def cue(template, **props):
    return {"id": "m1", "enabled": True, "template": template, "label": "x", "start_sec": 0.0, "end_sec": 6.0,
            "duration_sec": 6.0, "status": "rendered", "props": props}


class LongForm(unittest.TestCase):
    def test_year_fix_never_touches_price_dates(self):
        c = cue("stock_price_trace", ticker="BMNR", priceDates=list(WEEKS), callout="Dec 2, 2025")
        mot.replace_year_in_cue(c, 2025, 2026)
        self.assertEqual(c["props"]["priceDates"], WEEKS)
        self.assertEqual(c["props"]["callout"], "Dec 2, 2026")

    def test_saved_wrong_dates_are_put_right_once(self):
        c = cue("stock_price_trace", ticker="BMNR", pricePoints=[1, 2, 3, 4], priceDates=["2026-12-22", "2026-12-29", *WEEKS[2:]])
        old = mot._cue_hash(c)
        self.assertEqual(mot.repair_cues([c]), 1)
        self.assertEqual((c["props"]["priceDates"], c["status"]), (WEEKS, "planned"))
        self.assertNotEqual(mot._cue_hash(c), old)
        c["status"] = "rendered"
        self.assertEqual((mot.repair_cues([c]), c["status"]), (0, "rendered"))

    def test_script_notes_never_reach_the_screen(self):
        c = cue("pip_stat_frame", footerNote="Approved Script: Sunday position", metrics=[{"label": "Approved script - low", "value": "1"}])
        mot.repair_cues([c])
        self.assertEqual(c["props"]["footerNote"], "Sunday position")
        self.assertEqual(c["props"]["metrics"][0]["label"], "low")
        self.assertEqual(mot._drop_script_notes("Approved scripts cost more"), "Approved scripts cost more")

    def test_only_faulty_old_renders_are_redone(self):
        good = [cue("revenue_bars", bars=[{"value": 1, "display": "$1B"}, {"value": 2, "display": "$2B"}]),
                cue("price_vs_fundamentals", gapSub="Bigger business, same price"),
                cue("pip_stat_frame", metrics=[{"value": "-$1.3B"}, {"value": "2%", "highlight": True}])]
        hashes = [mot._cue_hash(c) for c in good]
        self.assertEqual(mot.repair_cues(good), 0)
        self.assertEqual([mot._cue_hash(c) for c in good], hashes)
        bad = [cue("revenue_bars", bars=[{"value": -365, "display": "-$365M"}, {"value": 47.7, "display": "+$47.7M"}]),
               cue("revenue_bars", bars=[{"value": 900, "display": "$900M"}, {"value": 1.2, "display": "$1.2B"}]),
               cue("price_vs_fundamentals", gapSub="Must clear 7,400 for conviction"),
               cue("pip_stat_frame", metrics=[{"value": "-$1.3B", "highlight": True}])]
        self.assertEqual(mot.repair_cues(bad), 4)

    def test_price_chart_without_prices_is_refused(self):
        with self.assertRaisesRegex(FileNotFoundError, "No price history was found for ANTH"):
            mot._stage_cue_media(cue("stock_price_trace", ticker="ANTH"), ROOT, "t")


class Shorts(unittest.TestCase):
    SPEC = {"title": "t", "beats": [
        {"id": "b1", "kind": "motion", "template": "short_verdict_stamp", "start": 0, "end": 5,
         "props": {"stamp": "WATCH", "headline": "Wait and see"}},
        {"id": "b2", "kind": "motion", "template": "short_stock_trace", "start": 5, "end": 10, "props": {"ticker": "MACRO"}}]}

    def test_missing_prices_put_tevis_on_camera(self):
        with mock.patch.object(mot, "fetch_ticker_history", return_value=None):
            beats = sv.load_beat_prices(self.SPEC["beats"])
        plan = sv.plan_intro_and_beats({**self.SPEC, "beats": beats}, 10.0, "presenter_cutout")
        self.assertEqual([b["kind"] for b in plan["beats"]], ["motion", "camera"])
        self.assertEqual(sv.missing_prices_text(plan["held"]), "1 price chart left out: no prices found for MACRO")
        issues = sqa._audit_short_spec_deterministically(self.SPEC, {"has_audio": True}, [], None, plan["held"])
        self.assertIn("missing_prices", [i["category"] for i in issues])

    def test_found_prices_keep_the_chart(self):
        found = {"pricePoints": [1, 2, 3, 4], "currency": "USD", "companyName": "S&P"}
        with mock.patch.object(mot, "fetch_ticker_history", return_value=found):
            beats = sv.load_beat_prices(self.SPEC["beats"])
        self.assertEqual(beats[1]["props"]["pricePoints"], [1, 2, 3, 4])
        self.assertEqual(sv.plan_intro_and_beats({**self.SPEC, "beats": beats}, 10.0, "presenter_cutout")["held"], [])

    def test_captions_sit_above_his_head(self):
        # In real cutout Shorts the top of his head is about 1222 to 1355 px down.
        self.assertLess(sv._default_caption_y_for_layout("presenter_cutout") + 60, 1222)

    def test_permission_error_on_one_exhibit_marks_error_without_aborting_batch(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            cues = [
                {"id": "c_perm", "template": "media_showcase", "enabled": True, "duration_sec": 5.0,
                 "props": {"imagePath": "/protected/exhibit.png"}},
            ]
            with mock.patch.object(mot, "find_motion_engine_dir", return_value=Path(td)), \
                 mock.patch.object(mot, "_build_remotion_runtime", return_value=(["npx", "remotion"], {})), \
                 mock.patch.object(mot.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="")), \
                 mock.patch.object(mot, "_stage_cue_media", side_effect=PermissionError("Operation not permitted")):
                out = mot.render_motion_cues_batch(cues, Path(td) / "out")
            self.assertEqual(out[0]["status"], "error")
            self.assertIn("Operation not permitted", out[0]["error"])


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ChartScale(unittest.TestCase):
    def test_bar_heights_match_their_labels(self):
        js = """
        import { comparableValues as v, signedBars, splitNote, isNegative } from './motion_engine/src/chartScale.ts';
        const r = (value, display) => ({ value, display });
        console.log(JSON.stringify({
          same: v([r(45, '$45B'), r(-14, '-$14B')]),
          mixedScale: v([r(900, '$900M'), r(1.2, '$1.2B')]),
          mixedUnit: v([r(80, '$80.00'), r(100, '$100.00'), r(9.5, '$9.50/yr'), r(33.25, '$33.25M/yr Total')]),
          words: v([r(3, '3 Beats'), r(5, '5 Misses')]),
          bars: signedBars([-365, -22, 47.7], 412.7),
          split: [splitNote('Must clear 7,400 for conviction'), splitNote('Bigger business, same price')],
          neg: ['-$1.3B', '−6%', '+4%', 'Non-GAAP'].map(isNegative),
        }));"""
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["same"], [45, -14])
        self.assertEqual(got["mixedScale"], [9e8, 1.2e9])
        self.assertIsNone(got["mixedUnit"])
        self.assertEqual(got["words"], [3, 5])
        self.assertAlmostEqual(got["bars"]["below"], 365)
        self.assertAlmostEqual(got["bars"]["bars"][0], -365)
        self.assertEqual(got["split"], [["Must clear 7,400 for conviction"], ["Bigger business,", "same price"]])
        self.assertEqual(got["neg"], [True, True, False, False])



class WhileItIsMade(unittest.TestCase):
    def test_a_refresh_of_the_list_leaves_the_file_being_made_alone(self):
        with tempfile.TemporaryDirectory() as td:
            half = Path(td) / "m_1_stat.rendering.mp4"

            def render(cues, out_dir, *a, **k):
                half.write_bytes(b"x")
                mot.reconcile_motion_cues_with_disk(cues, out_dir)  # what opening the list does
                self.assertTrue(half.exists())
                raise RuntimeError("stopped")

            with mock.patch.object(mot, "_render_batch", render), self.assertRaises(RuntimeError):
                mot.render_motion_cues_batch([], Path(td), only_cue_ids={"m_1"})
            mot.reconcile_motion_cues_with_disk([], Path(td))
            self.assertFalse(half.exists(), "a real leftover is still cleaned up")


if __name__ == "__main__":
    unittest.main()
