"""The clean graphics look: which graphics get it, how its files are told apart, and the rules behind its layouts."""
import json
import shutil
import subprocess
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import cc_config
import cc_motion as mot
import cc_roughcut as rc
import cc_short_video as sv

ROOT = Path(__file__).resolve().parents[1]


def cue(template, cid="m1", **extra):
    return {"id": cid, "enabled": True, "template": template, "label": "x", "start_sec": 0.0, "end_sec": 6.0, "duration_sec": 6.0,
            "transparent": template in mot.OVERLAY_TEMPLATES, "status": "rendered", "props": {}, **extra}


class Look(unittest.TestCase):
    def test_every_clean_design_is_drawn_by_the_engine(self):
        src = (ROOT / "motion_engine/src/cleanDesigns.tsx").read_text()
        table = src[src.index("export const CLEAN_DESIGNS"):]
        self.assertEqual({t for t in mot.CLEAN_TEMPLATES if f"  {t}: " in table}, mot.CLEAN_TEMPLATES)
        self.assertEqual(table.count(": Clean"), len(mot.CLEAN_TEMPLATES))
        self.assertEqual(mot.CLEAN_TEMPLATES, set(mot.VALID_TEMPLATES))

    def test_clean_is_the_default_and_repeating_changes_nothing(self):
        self.assertEqual(cc_config.DEFAULT_CONFIG["motion_look"], "clean")
        cues = [cue("stat_hero"), cue("news_callout", "m2"), cue("pip_stat_frame", "m3", enabled=False)]
        old = mot._cue_hash(cues[0])
        self.assertEqual(mot.apply_look(cues, look="clean"), 2)
        self.assertEqual((cues[0]["look"], cues[0]["transparent"], cues[0]["status"]), ("clean", True, "planned"))
        self.assertNotEqual(mot._cue_hash(cues[0]), old)
        self.assertEqual((cues[1]["look"], cues[1]["transparent"]), ("clean", False))
        self.assertNotIn("look", cues[2])
        self.assertEqual(mot.apply_look(cues, look="clean"), 0)

    def test_classic_gives_back_the_old_graphic(self):
        c = cue("stat_hero")
        old = mot._cue_hash({**c})
        mot.apply_look([c], look="clean")
        self.assertEqual(mot.apply_look([c], look="classic"), 1)
        self.assertEqual((mot._cue_hash(c), c["transparent"]), (old, False))
        self.assertEqual(mot.apply_look([cue("stat_hero")], look="classic"), 0)

    def test_rendering_one_graphic_leaves_the_others_alone(self):
        cues = [cue("stat_hero", "a"), cue("revenue_bars", "b")]
        self.assertEqual(mot.apply_look(cues, {"b"}, look="clean"), 1)
        self.assertNotIn("look", cues[0])

    def test_a_changed_design_is_drawn_the_right_way(self):
        c = cue("news_callout", look="clean", transparent=True)  # was a big number beside Tevis
        self.assertEqual(mot.apply_look([c], look="clean"), 1)
        self.assertEqual((c["look"], c["transparent"], c["status"]), ("clean", False, "planned"))

    def test_every_full_screen_design_sets_its_text_color_and_font(self):
        """Without them the browser draws black Times on navy, which is what happened to a slide's title."""
        roots = [(f.name, line.strip()) for f in (Path(mot.__file__).parent / "motion_engine/src").glob("*.tsx") for line in f.read_text().splitlines()
                 if re.search(r"inset: 0,.*background: c\.bg\b", line)]
        self.assertEqual([name for name, _ in roots], ["cleanKit.tsx"], "full-screen designs share the one page, Slide, with its background")
        for name, line in roots:
            self.assertTrue("color: c.ink" in line and "fontFamily: c.font" in line, (name, line[:120]))

    def test_a_design_that_never_stands_still_keeps_moving_when_stretched(self):
        self.assertEqual([mot._moving_tail_sec(cue(t, look="clean")) for t in ("money_flow", "geo_map_story", "stat_hero")], [mot.MOTION_EXTEND_HANDLE_SEC] * 2 + [0.0])
        src = Path(mot.__file__).parent / "motion_engine/src"
        self.assertIn("p.tailSec", (src / "Root.tsx").read_text())
        self.assertIn("durationInFrames / fps - tail", (src / "cleanKit.tsx").read_text(), "the extra seconds mustn't slow the graphic down")
        # Anything new that loops has to be listed too
        loops = {f.name for f in src.glob("Clean*.tsx") if f.name != "CleanShorts.tsx" and re.search(r"c\.s - [^;\n]*\) % ", f.read_text())}
        self.assertEqual(loops, {"CleanNext.tsx", "CleanMap.tsx"})

    def test_a_slide_with_the_black_title_is_made_again_once(self):
        def slide(**props):
            return cue("media_showcase", look="clean", status="rendered", props={"headline": "NVDA Revenue", "speech": {"focus": [{"at": 1}]}, **props})
        hit, no_title, still = slide(), slide(headline=""), slide(speech={})
        self.assertEqual(mot.repair_cues([hit, no_title, still]), 1)
        self.assertEqual([c["status"] for c in (hit, no_title, still)], ["planned", "rendered", "rendered"])
        hit["status"] = "rendered"
        self.assertEqual(mot.repair_cues([hit]), 0)

    def test_a_finished_exhibit_is_kept_when_the_plan_is_made_again(self):
        with tempfile.TemporaryDirectory() as d:
            done = cue("media_showcase", source_placement_id="p1", props={"headline": "Backlog"})
            mot.apply_look([done], look="clean")
            path = Path(d) / "x.mp4"
            path.write_bytes(b"0")
            done.update(rendered_path=str(path), render_hash=mot._cue_hash(done), status="rendered")
            fresh = cue("media_showcase", source_placement_id="p1", props={"headline": "Backlog"}, status="planned")
            merged = mot.weave_cues_with_framed_phase3([], [fresh], [done])
            self.assertEqual(mot.apply_look(merged, look="clean"), 0)
            self.assertEqual((merged[0]["status"], merged[0]["rendered_path"]), ("rendered", str(path)))

    def test_camera_is_only_shrunk_for_graphics_with_a_window(self):
        with tempfile.TemporaryDirectory() as d:
            c = cue("pip_stat_frame")
            classic, _, _ = mot.expected_cue_output_path(c, Path(d))
            mot.apply_look([c], look="clean")
            clean, _, overlay = mot.expected_cue_output_path(c, Path(d))
            self.assertTrue(overlay)
            self.assertTrue(rc._is_pip_cutout_visual({"template": "pip_stat_frame", "file_path": str(classic)}))
            self.assertFalse(rc._is_pip_cutout_visual({"template": "pip_stat_frame", "file_path": str(clean)}))
            # A classic render on disk is never mistaken for the clean one.
            classic.write_bytes(b"0" * 20_000)
            self.assertIsNone(mot.find_existing_cue_media(c, Path(d)))

    def test_export_keeps_the_camera_full_size_beside_a_clean_graphic(self):
        vinfo = {"width": 1920, "height": 1080, "fps_num": 30, "fps_den": 1, "duration": 60.0, "has_audio": True}
        tl = {"fps_num": 30, "fps_den": 1, "fps": 30.0, "raw_duration": 60.0, "total_frames": 1200, "kept_duration": 40.0, "cut_pct": 33.0, "clip_count": 1, "clips": [{"index": 1, "start": 0.0, "end": 40.0, "raw_start": 0.0, "raw_end": 40.0,
                                                       "start_frame": 0, "end_frame": 1200, "duration_frames": 1200, "label": "C1"}]}
        shrunk = {}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rc, "compute_pip_fcpxml_transform", return_value=(24.0, 1.0, 0.94)):
            src = Path(d) / "talk.mp4"
            src.write_bytes(b"0")
            for look in ("classic", "clean"):
                c = cue("pip_stat_frame")
                mot.apply_look([c], look=look)
                path, _, _ = mot.expected_cue_output_path(c, Path(d))
                path.write_bytes(b"0")
                visual = {"id": "v", "kind": "motion_graphic", "media_type": "video", "file_path": str(path), "filename": path.name,
                          "template": "pip_stat_frame", "width": 1920, "height": 1080, "enabled": True, "start_sec": 5.0, "end_sec": 11.0,
                          "duration_sec": 6.0, "native_duration_sec": 16.0, "fps_num": 30, "fps_den": 1, "has_audio": False}
                out = Path(d) / f"{look}.fcpxml"
                rc.export_fcpxml(str(src), vinfo, tl, str(out), mode="prevet_multitrack", units=[], visuals=[visual], prevet_data={})
                root = ET.parse(out).getroot()
                self.assertIn(path.name, out.read_text())
                shrunk[look] = any(t.get("scale", "").startswith("0.94") for t in root.iter("adjust-transform"))
        self.assertEqual(shrunk, {"classic": True, "clean": False})

    def test_dated_charts_are_drawn_again_once(self):
        c = cue("pip_chart_frame", props={"ticker": "MU", "priceDates": ["2025-12-22", "2026-12-18"], "pricePoints": [1, 2]})
        old = mot._cue_hash(c)
        self.assertEqual(mot.repair_cues([c]), 1)
        self.assertNotEqual(mot._cue_hash(c), old)
        self.assertEqual(mot.repair_cues([c]), 0)

    def test_new_plans_start_with_the_chosen_look(self):
        plan = json.dumps([{"template": "stat_hero", "start_sec": 2, "end_sec": 8, "props": {"statNumber": 5, "suffix": "%", "statUnit": "of all ETH"}}])
        units = [{"id": "u1", "keep": True, "start": 0.0, "end": 60.0, "text": "They own 5% of all ETH now."}]
        for look in ("clean", "classic"):
            with mock.patch.object(mot, "load_config", return_value={"motion_look": look}), \
                    mock.patch.object(mot, "ensure_mandatory_stock_price_trace", side_effect=lambda cues, *a, **k: cues):
                got = [c for c in mot.parse_pasted_cue_plan(plan, units) if c["template"] == "stat_hero"][0]
            self.assertEqual((got.get("look"), got["transparent"]), ("clean", True) if look == "clean" else (None, False))


class ShortsLook(unittest.TestCase):
    def test_every_clean_card_is_drawn_by_the_engine(self):
        src = (ROOT / "motion_engine/src/CleanShorts.tsx").read_text()
        table = src[src.index("export const CLEAN_SHORTS"):]
        self.assertEqual({t for t in sv.CLEAN_SHORT_TEMPLATES if f"  {t}: " in table}, sv.CLEAN_SHORT_TEMPLATES)
        self.assertEqual(table.count("  short_"), len(sv.CLEAN_SHORT_TEMPLATES))
        self.assertEqual(sv.CLEAN_SHORT_TEMPLATES & sv.OVERLAY_SHORT_TEMPLATES, {"short_hook_banner"})

    def test_shorts_follow_the_look_in_settings(self):
        sent = []

        class Worker:
            def __init__(self, *a, **k): pass
            def start(self, **k): return True
            def close(self): pass
            def render_clip(self, payload, **k):
                sent.append(payload)
                Path(payload["outputLocation"]).write_bytes(b"0" * 20_000)
                return "ok", ""

        jobs = [{"id": "a", "template": "short_stat_punch", "duration_sec": 4.5, "props": {"statNumber": 5}},
                {"id": "b", "template": "short_captions_layer", "duration_sec": 4.5, "props": {}}]
        for look in ("clean", "classic"):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(sv, "load_config", return_value={"motion_look": look}), \
                    mock.patch.object(mot, "_PersistentRemotionWorker", Worker), mock.patch.object(mot, "_build_remotion_runtime", return_value=([], {})), \
                    mock.patch.object(mot, "_build_node_batch_cmd", return_value=["x"]), mock.patch.object(sv, "_get_cached_short_remotion_bundle", return_value=Path(d)):
                sent.clear()
                clips = sv.render_short_remotion_clips(jobs, Path(d))
                stills = sv.render_short_remotion_stills([{**j, "frame": 48} for j in jobs], Path(d))
            self.assertEqual([p["inputProps"].get("look") for p in sent], ["clean" if look == "clean" else None, None] * 2)
            self.assertEqual([p["frame"] for p in sent[2:]], [133 if look == "clean" else 48, 48])
            self.assertEqual((len(clips), len(stills)), (2, 2))

    def test_an_empty_card_shows_tevis_instead_of_example_numbers(self):
        beat = {"id": "b1", "kind": "motion", "start": 0.0, "end": 5.0, "template": "short_bars_compare", "props": {"ticker": "MARKET"}}
        full = {**beat, "id": "b2", "start": 5.0, "end": 10.0, "template": "short_metric_counter", "props": {"label": "Sales", "toValue": 0}}
        self.assertEqual([sv.nothing_to_show(b) for b in (beat, full, {**beat, "kind": "image"}, {**beat, "template": "short_stock_trace"})], [True, False, False, False])
        plan = sv.plan_intro_and_beats({"beats": [beat, {**full, "template": "short_verdict_stamp", "props": {"stamp": "NOISE"}}]}, 10.0, "presenter_cutout")
        self.assertEqual([b.get("kind") for b in plan["beats"]], ["camera", "motion"])
        self.assertEqual([h["id"] for h in plan["held"]], ["b1"])


@unittest.skipUnless(shutil.which("node"), "node not installed")
class LayoutRules(unittest.TestCase):
    def test_rules(self):
        js = """
        import * as c from './motion_engine/src/chartScale.ts';
        const p = { ticker: 'BMNR', leftTitle: 'ClickHouse Target', rightTitle: 'Tesla' };
        console.log(JSON.stringify({
          amounts: ['$359M', '\u2212$1.3B', '45 Days', '$3 Billion', '2027', '10 / 10', 'DEC 9', '$20M - $25M', '$9.50/yr'].map((x) => c.readAmount(x)?.value ?? null),
          unit: [c.sameUnit(c.readAmount('1 Year'), c.readAmount('2.0 Years')), c.sameUnit(c.readAmount('800Gb'), c.readAmount('1.6Tb'))],
          when: [['2 Weeks Ago', 'Current Cash'], ['Prior Base Price', 'Current Base Price'], ['2027 Planned CapEx', 'Current Market Cap'], ['SpaceX Valuation', 'Tesla Valuation']].map((x) => c.isBeforeAfter(...x)),
          change: [['$359M', '$211M'], ['73%', '71%'], ['$900M', '$1.2B']].map(([a, b]) => c.changeLabel(c.readAmount(a), c.readAmount(b))),
          oneIn: [5, 10, 33.3, 51, 1].map(c.oneIn),
          ticks: [c.roundTicks(8, 34), c.roundTicks(40000, 97000), c.roundTicks(9, 29)],
          lead: ['$121M Common Stock Buyback', '76 Straight Weeks', '50 to 75 bps Tightening', '2027 Outlook', 'Q4 Rally', '50 bps Cut'].map((x) => c.leadingAmount(x)[0]),
          point: [c.splitPoint('+$47.7M Inflows: Replaces only 1.4%'), c.splitPoint('ETF Outflows ($3.4B)'), c.splitPoint('One point')],
          dates: c.prettyDates({ priceDates: ['2025-12-22', '2026-01-05'], dateLabels: ["Dec '25", 'Dec 02', '2026'], imagePath: '/x/2025-12-22/a.png',
            events: [{ date: '2026-03-01', n: 3 }], note: 'As of 2026-12-18, FY 2026-27', id: 'a-2025-12-22-b' }),
          calm: ['BALANCE SHEET DRAIN', 'CLICKHOUSE VS. THE AI ETF', 'BMNR Q3 FCF', '$12.67', 'Already Fine', 'BMNP PREFERRED', 'NET GAP: $1.5B', 'SPACEX CAPEX ATH', 'CATALYST A', 'NJ & PA'].map((x) => c.calmCase(x, p)),
        }));"""
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["amounts"], [359e6, -1.3e9, 45, 3e9, None, None, None, None, 9.5])
        self.assertEqual(got["unit"], [True, False])
        self.assertEqual(got["when"], [True, True, False, False])
        self.assertEqual(got["change"], ["−$148M", "−2 pts", ""])
        self.assertEqual(got["oneIn"], [20, 10, None, None, None])
        self.assertEqual(got["ticks"], [[10, 20, 30], [40000, 60000, 80000], [10, 15, 20, 25]])
        self.assertEqual(got["lead"], ["$121M", "76", "", "", "", "50 bps"])
        self.assertEqual(got["point"], [["+$47.7M Inflows", "Replaces only 1.4%"], ["ETF Outflows", "$3.4B"], ["One point", ""]])
        self.assertEqual(got["dates"], {"priceDates": ["Dec 22, 2025", "Jan 5, 2026"], "dateLabels": ["Dec 2025", "Dec 2", "2026"],
                                        "imagePath": "/x/2025-12-22/a.png", "events": [{"date": "Mar 1, 2026", "n": 3}],
                                        "note": "As of Dec 18, 2026, FY 2026-27", "id": "a-2025-12-22-b"})
        self.assertEqual(got["calm"], ["Balance Sheet Drain", "ClickHouse vs. the AI ETF", "BMNR Q3 FCF", "$12.67", "Already Fine", "BMNP Preferred", "Net Gap: $1.5B", "SpaceX CapEx ATH", "Catalyst A", "NJ & PA"])


if __name__ == "__main__":
    unittest.main()
