"""Automated QA regression test suite for ClipCutter Motion Graphics Studio (P0 -> P3)."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cc_motion as mot
import cc_roughcut as rc


def _fcpx_dur_sec(dur_str: str) -> float:
    s = dur_str.rstrip("s")
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b)
    return float(s)


class TestP0Fixes(unittest.TestCase):
    """P0 #1 (FCPXML V3 overlap matching) & P0 #2 (clean viewer-facing exhibit captions)."""

    def test_p0_1_visual_starting_2_frames_before_kept_clip_is_not_dropped_or_crushed(self):
        """A cue starting 0.04s before a kept clip's start_frame must snap forward at full duration,
        NEVER drop and NEVER snap backward onto the previous clip's last frame (0.03s flash)."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "src.mp4"
            src.write_bytes(b"0" * 512)
            v1 = td_p / "m1.mp4"
            v2 = td_p / "m2.mp4"
            v1.write_bytes(b"0" * 512)
            v2.write_bytes(b"0" * 512)

            vinfo = {
                "width": 1920, "height": 1080, "fps": 30.0, "fps_num": 30, "fps_den": 1,
                "duration": 120.0, "has_audio": True, "audio_rate": 48000, "audio_channels": 2,
            }
            # Clip 0 ends at 830.13s; Clip 1 starts at 831.67s (1.54s gap) -> cue starts at 831.63s (0.04s early!)
            # Clip 2 starts at 842.23s -> cue starts at 842.20s (0.03s early!)
            tl = {
                "fps": 30.0, "fps_num": 30, "fps_den": 1, "total_frames": 900,
                "kept_duration": 30.0, "raw_duration": 120.0, "cut_pct": 75.0, "clip_count": 3,
                "clips": [
                    {"index": 0, "start": 828.23, "end": 830.13, "raw_start": 828.23, "raw_end": 830.13,
                     "start_frame": 24847, "end_frame": 24904, "duration_frames": 57, "label": "Prev"},
                    {"index": 1, "start": 831.67, "end": 841.27, "raw_start": 831.67, "raw_end": 841.27,
                     "start_frame": 24950, "end_frame": 25238, "duration_frames": 288, "label": "Main1"},
                    {"index": 2, "start": 842.23, "end": 855.00, "raw_start": 842.23, "raw_end": 855.00,
                     "start_frame": 25267, "end_frame": 25650, "duration_frames": 383, "label": "Main2"},
                ],
            }
            visuals = [
                {
                    "id": "m1", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(v1), "filename": "m1.mp4", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 831.63, "end_sec": 841.25, "duration_sec": 9.62,
                    "native_duration_sec": 9.62, "fps_num": 30, "fps_den": 1, "has_audio": True,
                },
                {
                    "id": "m2", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(v2), "filename": "m2.mp4", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 842.20, "end_sec": 849.78, "duration_sec": 7.58,
                    "native_duration_sec": 7.58, "fps_num": 30, "fps_den": 1, "has_audio": True,
                },
            ]
            out_xml = td_p / "out.fcpxml"
            rc.export_fcpxml(str(src), vinfo, tl, str(out_xml), mode="prevet_multitrack", units=[], visuals=visuals, prevet_data={})

            root = ET.parse(out_xml).getroot()
            v2_vis = [el for el in root.iter("asset-clip") if el.attrib.get("lane") == "1" and el.attrib.get("ref") != "r2"]
            v3_vis = [el for el in root.iter("asset-clip") if el.attrib.get("lane") == "2"]
            self.assertEqual(len(v3_vis), 0, f"Expected 0 motion graphics on V3, got {len(v3_vis)}")
            self.assertEqual(len(v2_vis), 2, f"Expected both visuals exported on V2 (lane=1), got {len(v2_vis)}")
            durs = sorted(_fcpx_dur_sec(el.attrib["duration"]) for el in v2_vis)
            self.assertGreater(durs[0], 7.0, f"Visual crushed to flash duration: {durs}")
            self.assertGreater(durs[1], 9.0, f"Visual crushed to flash duration: {durs}")

    def test_spare_clips_on_track_2_keep_picture_and_sound_together(self):
        """Resolve only links the two when they come as one clip. As two clips, each has to be trimmed by hand."""
        vinfo = {"width": 1920, "height": 1080, "fps": 30.0, "fps_num": 30, "fps_den": 1, "duration": 30.0, "has_audio": True}
        clips = [{"index": i, "start": a, "end": b, "start_frame": a * 30, "end_frame": b * 30, "duration_frames": (b - a) * 30, "label": "x"} for i, (a, b) in enumerate([(0, 10), (20, 30)])]
        tl = {"fps": 30.0, "fps_num": 30, "fps_den": 1, "total_frames": 600, "raw_duration": 30.0, "kept_duration": 20.0, "clip_count": 2, "clips": clips}
        units = [{"uid": 1, "start": 0, "end": 10, "text": "One.", "keep": True}, {"uid": 2, "start": 12, "end": 15, "text": "Oops, again.", "keep": False}, {"uid": 3, "start": 20, "end": 30, "text": "Two.", "keep": True}]
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            src.write_bytes(b"0" * 512)
            for mode, start, length in (("prevet_multitrack", 12, 3), ("dual_track", 10, 10)):
                rc.export_fcpxml(str(src), vinfo, tl, str(Path(td) / "o.fcpxml"), mode=mode, units=units, visuals=[], prevet_data={"take_clusters": []})
                root = ET.parse(Path(td) / "o.fcpxml").getroot()
                both = {a.get("id") for a in root.iter("asset") if a.get("hasVideo") and a.get("hasAudio")}
                spare = [k for gap in root.iter("gap") for k in gap if k.tag == "asset-clip"]
                self.assertEqual([(k.get("lane"), k.get("ref") in both, _fcpx_dur_sec(k.get("start")), _fcpx_dur_sec(k.get("duration"))) for k in spare], [("1", True, start, length)], mode)

    def test_p0_1_real_job_zero_dropped_and_zero_flash_clips(self):
        """Regression test against Tevis's real 18-min 768 - nvda job if present on disk."""
        db_path = Path.home() / ".clipcutter" / "clipcutter.db"
        if not db_path.exists():
            self.skipTest("Live ClipCutter DB not present")
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", ("3ec35eb51866",)).fetchone()
        if not row:
            self.skipTest("Job 3ec35eb51866 not present")
        job = dict(row)
        analysis = json.loads(job["analysis_json"] or "{}")
        timeline = json.loads(job["timeline_json"] or "{}")
        vinfo = json.loads(job["video_info_json"] or "{}")
        vis = json.loads(job["visuals_json"] or "{}")
        pv = json.loads(job["prevet_json"] or "{}")
        m = json.loads(job["motion_json"] or "{}")
        cues = m.get("cues") or []
        pls = [p for p in vis["placements"] if p.get("kind") in ("title_card", "title_slide")] + mot.motion_cues_to_visual_placements(cues)

        with tempfile.TemporaryDirectory() as td:
            out_xml = Path(td) / "real_job.fcpxml"
            rc.export_fcpxml(
                job["video_path"], vinfo, timeline, str(out_xml),
                mode="prevet_multitrack", units=analysis["units"], visuals=pls, prevet_data=pv,
            )
            root = ET.parse(out_xml).getroot()
            v2_vis = [el for el in root.iter("asset-clip") if el.attrib.get("lane") == "1" and el.attrib.get("ref") != "r2"]
            v3_vis = [el for el in root.iter("asset-clip") if el.attrib.get("lane") == "2"]
            self.assertEqual(len(v3_vis), 0, f"Expected 0 visuals on V3 (all should sit on V2 lane=1), got {len(v3_vis)}")
            self.assertEqual(len(v2_vis), len(pls), f"Dropped {len(pls) - len(v2_vis)} visuals on real job!")
            # Verify zero visual/motion clip sits inside an outtake <gap> alongside an outtake
            for gap_el in root.iter("gap"):
                kids = list(gap_el)
                has_outtake = any(k.attrib.get("ref") == "r2" and k.attrib.get("lane") == "1" for k in kids)
                has_vis = any(k.attrib.get("ref") != "r2" and k.attrib.get("lane") == "1" for k in kids)
                self.assertFalse(has_outtake and has_vis, "Visual overlapped an outtake on V2 inside the same gap!")
            too_short = [
                (el.attrib["name"], _fcpx_dur_sec(el.attrib["duration"]))
                for el in v2_vis if _fcpx_dur_sec(el.attrib["duration"]) < 1.5
            ]
            self.assertEqual(too_short, [], f"Found flash V2 clips <1.5s: {too_short}")

    def test_p0_2_exhibit_captions_never_leak_internal_editor_notes_or_cut_mid_word(self):
        """Framed Phase 3 exhibits must use clean viewer headlines, proper source pills,
        empty non-duplicated sublines, and word-boundary truncation."""
        cap1 = mot._clean_exhibit_caption(
            "01_WSJ_Headline.png",
            "User-supplied WSJ capture, Dec 4; distinguish controls from financial statements.",
            "WSJ headline dropped today",
        )
        self.assertEqual(cap1, "WSJ Headline")
        self.assertEqual(mot._infer_source_pill("01_WSJ_Headline.png", "User-supplied WSJ capture"), "MARKET REPORT")

        cap2 = mot._clean_exhibit_caption(
            "04_Alibaba_Transcript.png",
            "User-supplied transcript excerpt; Scribd full transcript.",
            "",
        )
        self.assertEqual(cap2, "Alibaba Transcript")
        self.assertEqual(mot._infer_source_pill("04_Alibaba_Transcript.png", "transcript excerpt"), "TRANSCRIPT EXHIBIT")

        cap3 = mot._clean_exhibit_caption(
            "09_Filing_Headlines.png",
            "User-supplied newswire capture; SEC original linked in sourcebook.",
            "",
        )
        self.assertEqual(cap3, "Filing Headlines")
        self.assertEqual(mot._infer_source_pill("09_Filing_Headlines.png", "SEC filing"), "FILING EXHIBIT")
        # Never hardcode Fiscal.ai on chart/exhibit wrappers — blank lets channel branding show cleanly
        self.assertEqual(mot._infer_source_pill("05_Fiscal_Chart.png", "Fiscal.ai revenue chart"), "")

        # Generic screenshot filename should cleanly use non-editor note, word-boundary truncated
        cap4 = mot._clean_exhibit_caption(
            "Screenshot 2026-12-04.png",
            "Nvidia Data Center Revenue Growth Outpaces Consensus Estimates Through Fiscal Year Twenty Twenty Six",
            "",
        )
        self.assertLessEqual(len(cap4), 64)
        self.assertTrue(cap4.endswith("…"))
        self.assertNotIn("Estimat…", cap4)  # word-boundary only, never mid-word

        # build_hybrid_context must NOT duplicate headline into subline
        with tempfile.NamedTemporaryFile(suffix=".png") as tf:
            pls = [{
                "id": "p1", "kind": "slide", "enabled": True,
                "start_sec": 10.0, "end_sec": 16.0, "width": 1440, "height": 900,
                "filename": "01_WSJ_Headline.png", "file_path": tf.name,
                "note": "User-supplied WSJ capture, Dec 4; distinguish controls from financial statements.",
                "tickers": ["NVDA"],
            }]
            hyb = mot.build_hybrid_context(pls, {"p1": "frame_gold"}, [])
            self.assertEqual(len(hyb["framed_cues"]), 1)
            props = hyb["framed_cues"][0]["props"]
            self.assertEqual(props["headline"], "WSJ Headline")
            self.assertEqual(props["subline"], "")
            self.assertEqual(props["sourcePill"], "MARKET REPORT")


class TestP1Fixes(unittest.TestCase):
    """P1 #4 (Gemini Flash-Lite HTTP 400 fix) & P1 #5 (render merge safety & stale state cleanup)."""

    def test_p1_4_flash_lite_omits_thinking_config_and_succeeds_live(self):
        """gemini-3.5-flash-lite must NOT send thinkingConfig and must succeed live with saved key."""
        cfg_path = Path.home() / ".clipcutter" / "config.json"
        if not cfg_path.exists():
            self.skipTest("No live config.json")
        cfg = json.loads(cfg_path.read_text())
        key = (cfg.get("motion_director_api_key") or cfg.get("llm_editor_api_key") or "").strip()
        if not key:
            self.skipTest("No Gemini API key configured")
        txt, used = mot._call_gemini_director('Return JSON array: [{"template":"stat_hero","start_sec":1,"end_sec":5,"label":"Test","props":{"statNumber":10}}]', key, model="gemini-3.5-flash-lite")
        self.assertEqual(used, "gemini-3.5-flash-lite", f"Expected flash-lite directly, fell back to {used}")
        arr = mot._extract_json_array(txt)
        self.assertGreaterEqual(len(arr), 1)

    def test_p1_5_render_merge_preserves_concurrent_user_edits_and_deletions(self):
        """Concurrent cue renames, toggles, deletions, and music changes must survive worker saves."""
        c1 = {"id": "c1", "enabled": True, "template": "stat_hero", "duration_sec": 5.0, "label": "Orig 1", "props": {"statNumber": 10}, "status": "planned"}
        c2 = {"id": "c2", "enabled": True, "template": "stat_hero", "duration_sec": 5.0, "label": "Orig 2", "props": {"statNumber": 20}, "status": "planned"}
        c1_hash = mot._cue_hash(c1)

        # Simulate user editing c1.enabled=False, renaming c1, changing music_mode='off', and DELETING c2 mid-render!
        fresh_motion = {
            "music_mode": "off",
            "cues": [{**c1, "enabled": False, "label": "User Renamed 1"}],
        }
        # Worker finishes rendering BOTH c1 and c2 from its stale snapshot
        worker_rendered = [
            {**c1, "status": "rendered", "rendered_path": "/tmp/c1.mp4", "render_hash": c1_hash},
            {**c2, "status": "rendered", "rendered_path": "/tmp/c2.mp4", "render_hash": mot._cue_hash(c2)},
        ]
        merged = mot.merge_render_results_into_motion(fresh_motion, worker_rendered)
        self.assertEqual(merged["music_mode"], "off")
        self.assertEqual(len(merged["cues"]), 1, "Deleted cue c2 must NOT be resurrected!")
        self.assertEqual(merged["cues"][0]["enabled"], False, "User toggle must NOT be overwritten!")
        self.assertEqual(merged["cues"][0]["label"], "User Renamed 1", "User label edit must NOT be overwritten!")
        self.assertEqual(merged["cues"][0]["status"], "rendered")
        self.assertEqual(merged["cues"][0]["rendered_path"], "/tmp/c1.mp4")


class TestP2AndP3Fixes(unittest.TestCase):
    """P2 #6 (clipboard), #7 (agy whitelist), #8 (per-slide suppress), #9 (clear/timing), #10 (0-outtake UI), P3 #12 (dedup)."""

    def test_p2_6_and_10_index_html_clipboard_and_zero_outtake_layout(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("api('POST', '/api/clipboard'", html)
        self.assertIn("const hasV2Track =", html)

    def test_p2_7_agy_whitelisted_in_config_route(self):
        py = (ROOT / "clipcutter.py").read_text(encoding="utf-8")
        self.assertIn('("off", "agy", "gemini", "openai", "anthropic", "mlx")', py)

    def test_p2_8_per_slide_upgrade_suppression_does_not_drop_uncovered_slides(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tf:
            pl_covered = {"id": "p1", "start_sec": 20.0, "end_sec": 28.0}
            pl_uncovered = {"id": "p2", "start_sec": 120.0, "end_sec": 128.0}
            cues = [{
                "id": "m1", "enabled": True, "status": "rendered",
                "rendered_path": tf.name, "start_sec": 21.0, "end_sec": 27.0,
            }]
            self.assertTrue(mot.should_suppress_raw_phase3_placement(pl_covered, "upgrade_motion", cues))
            self.assertFalse(mot.should_suppress_raw_phase3_placement(pl_uncovered, "upgrade_motion", cues))
            self.assertTrue(mot.should_suppress_raw_phase3_placement(pl_uncovered, "skip", cues))
            self.assertFalse(mot.should_suppress_raw_phase3_placement(pl_covered, "keep_raw", cues))

    def test_p2_9_clear_preserves_phase3_and_duration_change_invalidates_render(self):
        py = (ROOT / "clipcutter.py").read_text(encoding="utf-8")
        self.assertIn('if c.get("source_placement_id")', py)
        self.assertIn('abs(float(c.get("duration_sec") or 0.0) - old_dur) > 0.05', py)

    def test_p3_12_consecutive_stat_hero_across_chunk_boundary_deduped(self):
        raw = [
            {"template": "stat_hero", "start_sec": 10.0, "end_sec": 15.0, "label": "First Stat",
             "props": {"pill": "REVENUE", "prefix": "$", "statNumber": 10, "suffix": "B", "statUnit": "ARR"}},
            {"template": "stat_hero", "start_sec": 25.0, "end_sec": 30.0, "label": "Second Stat",
             "props": {"pill": "CAPEX", "prefix": "$", "statNumber": 50, "suffix": "B", "statUnit": "AI Capex"}},
        ]
        units = [{"uid": 0, "start": 0.0, "end": 60.0, "keep": True, "text": "test"}]
        cues = mot.normalize_and_enrich_cues(raw, units, max_duration=60.0)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["template"], "stat_hero")
        self.assertEqual(cues[1]["template"], "news_callout")
        self.assertEqual(cues[1]["props"]["highlight"], "$50B")


class TestStorageAndHevcAlpha(unittest.TestCase):
    """P1 #3 + P3 #11: HEVC-with-Alpha compression & strict-containment manual Free Disk Space."""

    def test_free_job_cache_space_only_deletes_internal_cache_never_raw_video(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            raw_vid = td_p / "original_raw_video.mp4"
            raw_vid.write_bytes(b"R" * 4096)
            p3_img = td_p / "phase3_fiscal.png"
            p3_img.write_bytes(b"P" * 2048)

            cache_dir = td_p / "cache_job1"
            (cache_dir / "motion").mkdir(parents=True)
            (cache_dir / "motion" / "c1.mp4").write_bytes(b"M" * (2 * 1024 * 1024))
            (cache_dir / "audio_16k.wav").write_bytes(b"W" * (1024 * 1024))
            cfr_inside = cache_dir / "cfr.mp4"
            cfr_inside.write_bytes(b"C" * (1024 * 1024))

            before = mot.compute_job_cache_bytes(cache_dir)
            self.assertGreaterEqual(before, 4 * 1024 * 1024)
            self.assertEqual(mot.format_bytes(1637 * 1024 * 1024), "1.60 GB")

            # Passing an external path as cfr_path must NEVER delete that external file!
            res_ext = mot.free_job_cache_space(cache_dir, cfr_path=str(raw_vid))
            self.assertTrue(raw_vid.exists(), "Original raw video must NEVER be deleted!")
            self.assertTrue(p3_img.exists(), "Phase 3 image must NEVER be deleted!")
            self.assertFalse((cache_dir / "motion").exists(), "motion/ cache should be deleted")
            self.assertFalse((cache_dir / "audio_16k.wav").exists(), "audio_16k.wav cache should be deleted")
            self.assertFalse(cfr_inside.exists(), "internal cfr.mp4 cache should be deleted")
            self.assertGreaterEqual(res_ext["freed_bytes"], 4 * 1024 * 1024)
            self.assertEqual(res_ext["remaining_bytes"], 0)

    def test_hevc_alpha_overlay_shrink_preserves_real_alpha_channel(self):
        """Render 1 transparent checklist_overlay via Remotion and verify HEVC-Alpha shrink & transparency."""
        import shutil, subprocess
        if not mot.find_motion_engine_dir():
            self.skipTest("Remotion engine not installed")
        with tempfile.TemporaryDirectory() as td:
            cue = {
                "id": "qa_ov", "enabled": True, "template": "checklist_overlay",
                "transparent": True, "duration_sec": 3.0, "label": "QA Alpha Test",
                "props": {"pill": "ALPHA CHECK", "items": [{"text": "Transparent BG", "positive": True, "delaySec": 0.2}]},
                "status": "planned",
            }
            out = mot.render_motion_cues_batch([cue], Path(td))
            self.assertEqual(out[0]["status"], "rendered", out[0])
            mov = Path(out[0]["rendered_path"])
            self.assertTrue(mov.exists())
            size_mb = mov.stat().st_size / (1024 * 1024)
            self.assertLess(size_mb, 8.0, f"Expected HEVC-Alpha <8 MB (not ~40+ MB ProRes), got {size_mb:.1f} MB")
            # Decode frame at t=1.5s as RGBA and verify top-left corner is 100% transparent (alpha == 0)
            raw_rgba = Path(td) / "f.rgba"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", "1.5", "-i", str(mov), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", str(raw_rgba)],
                check=True, capture_output=True,
            )
            buf = raw_rgba.read_bytes()
            tl_alpha = buf[(10 * 1920 + 10) * 4 + 3]
            max_alpha = max(buf[i + 3] for i in range(0, len(buf), 800))
            self.assertEqual(tl_alpha, 0, f"Top-left corner should be transparent (alpha=0), got {tl_alpha}")
            self.assertGreater(max_alpha, 200, f"Overlay card should have opaque pixels (>200), got {max_alpha}")
            # Verify exact 30.00 fps playback speed (no slow-motion / timescale stretch!)
            fps_out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,duration", "-of", "default=noprint_wrappers=1", str(mov)],
                text=True,
            )
            self.assertIn("avg_frame_rate=30/1", fps_out, f"Expected exact 30/1 fps, got: {fps_out}")

    def test_silent_motion_graphics_zero_sfx(self):
        """Verify Option 4 (Silent): motion graphics render with zero SFX audio tags & cache version bumped."""
        tsx = (ROOT / "motion_engine/src/DynamicMotionClip.tsx").read_text(encoding="utf-8")
        self.assertNotIn("<Audio", tsx, "Motion graphics must be 100% silent (Option 4) with zero <Audio> tags")
        self.assertNotIn("whoosh_soft.wav", tsx)
        self.assertNotIn("tactile_tick.wav", tsx)
        self.assertNotIn("whisper_pop.wav", tsx)
        cm = (ROOT / "cc_motion.py").read_text(encoding="utf-8")
        self.assertIn('"sfx_v": 3', cm, "Cache hash sfx_v must be bumped to 3 so old SFX clips re-render silent")
        cv = (ROOT / "cc_visuals.py").read_text(encoding="utf-8")
        self.assertIn('pl["has_audio"] = False', cv, "Title card placements must be forced silent (has_audio=False)")
        crc = (ROOT / "cc_roughcut.py").read_text(encoding="utf-8")
        self.assertIn('v.get("kind") != "title_card"', crc, "FCPXML export must never emit A3 audio for title_card clips")

    def test_new_5_templates_registered_and_prompt_documented(self):
        """Verify all 31 motion templates (incl. 12 new Tier 1-3 institutional templates) are registered in Python, TSX, Director prompt, and specialty caps."""
        new_5 = ("stock_price_trace", "lower_third_stat", "revenue_bars", "timeline_milestones", "verdict_gauge")
        pip_3 = ("pip_stat_frame", "pip_chart_frame", "pip_bullets_frame")
        pro_12 = (
            "bull_bear_matrix",
            "valuation_ladder",
            "waterfall_bridge",
            "scenario_projector",
            "ecosystem_flywheel",
            "chapter_bumper",
            "earnings_scorecard",
            "portfolio_allocation",
            "exec_quote_card",
            "pip_versus_frame",
            "risk_alert_overlay",
            "ticker_bug_overlay",
        )
        pro_overlays = ("pip_versus_frame", "risk_alert_overlay", "ticker_bug_overlay", "text_behind_head_hook")
        editorial_1 = ("geo_map_story",)
        self.assertEqual(len(mot.VALID_TEMPLATES), 39)
        self.assertIn("stock_drawdown_chart", mot.VALID_TEMPLATES)
        self.assertIn("lower_third_stat", mot.OVERLAY_TEMPLATES)
        for p_tpl in pip_3 + pro_overlays:
            self.assertIn(p_tpl, mot.OVERLAY_TEMPLATES)
            self.assertIn(p_tpl, mot.VALID_TEMPLATES)
            self.assertIn(p_tpl, mot.TEMPLATE_LABELS)
        tsx = (ROOT / "motion_engine/src/DynamicMotionClip.tsx").read_text(encoding="utf-8")
        units = [{"start": 0.0, "end": 120.0, "keep": True, "text": "Nvidia revenue grew 94 percent year over year."}]
        prompt = mot.build_director_prompt(units, density="high")
        self.assertIn("MANDATORY STOCK PRICE CHART RULE", prompt)
        self.assertIn("VISUAL PACING & STRICT TRIGGER RULES", prompt)
        for tpl in new_5 + pip_3 + pro_12 + editorial_1:
            self.assertIn(tpl, mot.VALID_TEMPLATES)
            self.assertIn(tpl, mot.TEMPLATE_LABELS)
            self.assertIn(f"'{tpl}'", tsx)
            self.assertIn(f'"{tpl}"', prompt)

        # Verify specialty per-video cap (max 1 bull_bear_matrix) & crisp chapter_bumper duration
        raw_cues = [
            {"template": "chapter_bumper", "start_sec": 10.0, "end_sec": 13.5, "props": {"partNumber": "PART 01", "title": "Intro"}},
            {"template": "bull_bear_matrix", "start_sec": 30.0, "end_sec": 37.0, "props": {"title": "First Matrix"}},
            {"template": "bull_bear_matrix", "start_sec": 60.0, "end_sec": 67.0, "props": {"title": "Duplicate Matrix Should Cap"}},
            {"template": "chapter_bumper", "start_sec": 45.0, "end_sec": 48.5, "props": {"partNumber": "PART 02", "title": "Too Close (<90s)"}},
        ]
        sanitized = mot.normalize_and_enrich_cues(raw_cues, units, max_duration=120.0)
        tpls = [c["template"] for c in sanitized]
        self.assertEqual(tpls.count("bull_bear_matrix"), 1, f"Expected max 1 bull_bear_matrix, got {tpls}")
        self.assertEqual(tpls.count("chapter_bumper"), 1, f"Expected chapter_bumper spaced >=90s, got {tpls}")
        bumper = next(c for c in sanitized if c["template"] == "chapter_bumper")
        self.assertLessEqual(bumper["duration_sec"], 4.6)

    def test_music_default_off_and_draggable_motion_handles(self):
        """Verify background music defaults to off, SceneTransition has no forced fade-out, and motion clips carry +10s Resolve handles."""
        import cc_config
        self.assertEqual(cc_config.DEFAULT_CONFIG["motion_music_mode"], "off")
        self.assertGreaterEqual(mot.MOTION_EXTEND_HANDLE_SEC, 8.0)

        theme_tsx = (ROOT / "motion_engine/src/theme.tsx").read_text(encoding="utf-8")
        self.assertNotIn("fadeOut", theme_tsx, "SceneTransition must not bake a fade-out so Resolve clips extend cleanly")

        # Short AI cue gets comfortable longer default duration (>=5.0s)
        units = [{"start": 0.0, "end": 60.0, "keep": True, "text": "Nvidia gross margins hit 75 percent."}]
        cues = mot.normalize_and_enrich_cues(
            [{"template": "pip_stat_frame", "start_sec": 5.0, "end_sec": 8.0, "props": {"ticker": "NVDA", "heroValue": "75%"}}],
            units,
            max_duration=60.0,
        )
        self.assertEqual(len(cues), 1)
        self.assertGreaterEqual(cues[0]["duration_sec"], 5.0)
        self.assertTrue(cues[0]["transparent"])

        # Placements preserve extended native_duration_sec for Resolve right-edge dragging
        with tempfile.NamedTemporaryFile(suffix=".mov") as tf:
            pls = mot.motion_cues_to_visual_placements([{
                "id": "m_handle",
                "enabled": True,
                "rendered_path": tf.name,
                "start_sec": 5.0,
                "end_sec": 11.0,
                "duration_sec": 6.0,
                "native_duration_sec": 16.0,
                "label": "Handle Test",
            }])
            self.assertEqual(len(pls), 1)
            self.assertEqual(pls[0]["duration_sec"], 6.0)
            self.assertEqual(pls[0]["native_duration_sec"], 16.0)

    def test_exchange_and_timeframe_normalization(self):
        """Verify Yahoo Finance exchange codes & natural-language timeframes normalize cleanly."""
        self.assertEqual(mot.normalize_exchange_name("NMS"), "NASDAQ")
        self.assertEqual(mot.normalize_exchange_name("NGM"), "NASDAQ")
        self.assertEqual(mot.normalize_exchange_name("NYQ"), "NYSE")
        self.assertEqual(mot.normalize_exchange_name("PCX"), "NYSE ARCA")
        self.assertEqual(mot.normalize_timeframe("monthly"), "1M")
        self.assertEqual(mot.normalize_timeframe("ytd"), "YTD")
        self.assertEqual(mot.normalize_timeframe("5 years"), "5Y")
        self.assertEqual(mot.normalize_timeframe("invalid"), "1Y")
        self.assertEqual(mot.infer_context_timeframe([{"keep": True, "text": "Over the past 5 years it compounded"}]), "5Y")
        self.assertEqual(mot.infer_context_timeframe([{"keep": True, "text": "Just in the past month shares dropped"}]), "1M")
        self.assertEqual(mot.infer_context_timeframe([{"keep": True, "text": "Let's review Nvidia earnings"}]), "1Y")

    def test_mandatory_stock_price_trace_injection_rule(self):
        """Verify deterministic fallback injects 1x stock_price_trace on stock videos without overlaps or duplicates."""
        from unittest.mock import patch

        fake_yf = {
            "ticker": "NVDA",
            "companyName": "NVIDIA Corporation",
            "exchange": "NASDAQ",
            "timeframe": "1Y",
            "pricePoints": [100.0, 112.0, 125.0, 140.0, 132.0, 155.0],
            "dateLabels": ["Jan '26", "Mar '26", "May '26", "Jul '26", "Sep '26", "Nov '26"],
            "latestPrice": 155.0,
        }
        units = [
            {"start": 0.0, "end": 12.0, "keep": True, "text": "Today we are breaking down Nvidia stock and its data center moat."},
            {"start": 12.0, "end": 45.0, "keep": True, "text": "Revenue hit 35 billion dollars this quarter."},
        ]
        existing = [
            {"id": "c1", "enabled": True, "template": "stat_hero", "start_sec": 4.0, "end_sec": 9.0, "duration_sec": 5.0, "props": {}}
        ]
        reserved = [{"start_sec": 9.5, "end_sec": 13.0, "label": "Title Card"}]

        with patch.object(mot, "fetch_ticker_history", return_value=fake_yf), patch.object(mot, "fetch_ticker_logo", return_value=""):
            out = mot.ensure_mandatory_stock_price_trace(existing, units, max_duration=45.0, reserved_windows=reserved, video_filename="768 - nvda.mp4")
            traces = [c for c in out if c["template"] == "stock_price_trace"]
            self.assertEqual(len(traces), 1, "Expected exactly 1 mandatory stock_price_trace injected")
            tr = traces[0]
            self.assertEqual(tr["props"]["ticker"], "NVDA")
            self.assertEqual(tr["props"]["exchange"], "NASDAQ")
            self.assertTrue(tr["has_real_prices"])
            # Must not collide with existing cue (4-9s) or reserved window (9.5-13s)
            self.assertGreaterEqual(tr["start_sec"], 13.4)

            # Calling again when one already exists must NOT duplicate it
            out2 = mot.ensure_mandatory_stock_price_trace(out, units, max_duration=45.0, reserved_windows=reserved, video_filename="768 - nvda.mp4")
            self.assertEqual(len([c for c in out2 if c["template"] == "stock_price_trace"]), 1)

            # Non-stock video must NOT get a fake stock chart injected
            generic_units = [{"start": 0.0, "end": 30.0, "keep": True, "text": "How to build a disciplined long term savings habit."}]
            out3 = mot.ensure_mandatory_stock_price_trace([], generic_units, max_duration=30.0, video_filename="799 - habits.mp4")
            self.assertEqual(out3, [])


class TestTitleLabArena(unittest.TestCase):
    def test_ticker_vs_macro_strategy_and_playbook_scoring(self):
        """Verify 5-Tier Ticker vs Macro Wrapper triage & 0-100 Playbook rule scoring."""
        import cc_title_lab as tlab

        # Tier 1 Core (SOFI) -> solo ticker recommended
        sofi = tlab.classify_ticker_strategy("SOFI")
        self.assertEqual(sofi["strategy_code"], "solo_ticker")
        s_good = tlab.score_title_against_playbook("SoFi Stock Just COLLAPSED... Here's What I'm BUYING (-30%)", "SOFI")
        s_bad = tlab.score_title_against_playbook("Should You Buy SoFi Stock Right Now?", "SOFI")
        self.assertGreater(s_good["score"], s_bad["score"] + 25, f"Good={s_good} vs Bad={s_bad}")
        self.assertGreaterEqual(s_good["score"], 85)

        # Tier 5 Cold (META) -> hide ticker into Macro/Portfolio wrapper (~3x CTR lift)
        meta = tlab.classify_ticker_strategy("META")
        self.assertEqual(meta["strategy_code"], "hide_ticker_wrapper")
        m_wrap = tlab.score_title_against_playbook("These 3 Stocks Are Trading at INSANE Discounts (Watch THIS)", "META")
        m_solo = tlab.score_title_against_playbook("Meta Stock IS BACK After Huge Quarter", "META")
        self.assertGreater(m_wrap["score"], m_solo["score"] + 30, f"Wrapped={m_wrap} vs Solo={m_solo}")

    def test_title_lab_loads_real_analytics_and_parses_manual_paste(self):
        """Verify Title Lab reads Tevis's real YouTube CSV & parses pasted Claude/ChatGPT lists."""
        import cc_title_lab as tlab

        ctx = tlab.load_title_analytics_context(ticker="NBIS", topic="Nebius earnings breakdown")
        self.assertEqual(ctx["ticker"], "NBIS")
        self.assertEqual(ctx["tier_info"]["strategy_code"], "solo_ticker")
        if ctx["benchmarks"]["csv_loaded"]:
            self.assertGreater(ctx["benchmarks"]["total_videos_analyzed"], 100)
            self.assertTrue(ctx["top_winners"], "Expected real top winners from CSV")

        pasted = """
        1. Nebius Stock Just DROPPED 25%... Here's What Wall Street MISSED
        2. I Just Bought $50K of NBIS Stock (Watch Before Earnings)
        3. Should You Buy Nebius Stock Today?
        """
        lane = tlab.parse_manual_contender_reply(pasted, "openai", ticker="NBIS", topic="Nebius pullback")
        self.assertEqual(lane["status"], "ok")
        self.assertEqual(len(lane["titles"]), 3)
        # Highest-scored title should NOT be the passive "Should You Buy?" question
        self.assertNotIn("Should You Buy", lane["titles"][0]["title"])

    def test_title_lab_flask_endpoints_status_and_score(self):
        """Verify live Flask /api/title-lab/status, /analytics, and /score endpoints return HTTP 200."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        r1 = client.get("/api/title-lab/status")
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        d1 = r1.get_json()
        self.assertTrue(d1["ok"])
        self.assertEqual(len(d1["contenders"]), 3)
        self.assertTrue(len(d1.get("philosophies") or []) >= 1)

        r2 = client.post("/api/title-lab/analytics", json={"ticker": "META"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json()["analytics"]["tier_info"]["strategy_code"], "hide_ticker_wrapper")

        r3 = client.post("/api/title-lab/score", json={"ticker": "SOFI", "title": "SoFi Stock Just COLLAPSED... Here's What I'm BUYING"})
        self.assertEqual(r3.status_code, 200)
        self.assertGreaterEqual(r3.get_json()["score"]["score"], 80)

        r4 = client.post("/api/title-lab/preview-prompt", json={
            "ticker": "NVDA",
            "topic": "Nvidia closed-door testimony",
            "hook_excerpt": "Nvidia scandal has just taken another major turn after 12 hours of testimony.",
            "script_excerpt": "Full body breakdown of Nvidia data center risk.",
            "runtime_min": 17.2,
        })
        self.assertEqual(r4.status_code, 200)
        prompt_txt = r4.get_json()["prompt"]
        self.assertIn("EXACT SPOKEN OPENING HOOK", prompt_txt)
        self.assertIn("17.2 min", prompt_txt)

        r4_concise = client.post("/api/title-lab/preview-prompt", json={
            "ticker": "NVDA",
            "topic": "Nvidia closed-door testimony",
            "hook_excerpt": "Nvidia scandal has just taken another major turn after 12 hours of testimony.",
            "script_excerpt": "Full body breakdown of Nvidia data center risk.",
            "runtime_min": 17.2,
            "philosophy_id": "concise",
        })
        self.assertEqual(r4_concise.status_code, 200)
        self.assertIn("Empirical Channel A/B Lift Findings", r4_concise.get_json()["prompt"])

        # Verify GUI-safe CLI env puts Node-based CLI dir (e.g. nvm Node v24) ahead of /usr/local/bin
        import cc_title_lab as tlab
        env = tlab._cli_env("/Users/test/.nvm/versions/node/v24.21.0/bin/codex")
        path_parts = env["PATH"].split(":")
        self.assertEqual(path_parts[0], "/Users/test/.nvm/versions/node/v24.21.0/bin")

        # Verify async race preparation returns running placeholders immediately
        prep = tlab.prepare_title_race(topic="NBIS Fireside Chat", ticker="NBIS", contenders=["claude", "gemini", "openai"])
        self.assertTrue(prep["initial_race"]["running"])
        self.assertEqual(len(prep["initial_race"]["contenders"]), 3)
        self.assertTrue(all(c["status"] == "running" for c in prep["initial_race"]["contenders"]))

    def test_extract_roughcut_video_brief_hook_ticker_and_arc(self):
        """Verify Rough Cut video brief extracts ticker, opening hook before transition, and full narrative arc."""
        import json
        import cc_title_lab as tlab

        fake_job = {
            "id": "rc_test_1",
            "video_filename": "768 - nvda.mp4",
            "status": "ready",
            "script_text": ("Intro paragraph about Nvidia testimony. " * 60) + ("Middle valuation math. " * 100) + ("Closing verdict on NVDA. " * 60),
            "timeline_json": json.dumps({"kept_duration": 1032.0}),
            "analysis_json": json.dumps({
                "units": [
                    {"start": 5.0, "end": 10.0, "keep": True, "text": "Nvidia just dropped a bombshell in Senate testimony."},
                    {"start": 10.5, "end": 15.0, "keep": False, "text": "Stumbled retake that was cut out."},
                    {"start": 15.5, "end": 22.0, "keep": True, "text": "Without further ado, let's get into the news."},
                    {"start": 23.0, "end": 35.0, "keep": True, "text": "Body section starts here after the hook."},
                ]
            }),
        }
        brief = tlab.extract_roughcut_video_brief(fake_job)
        self.assertEqual(brief["ticker"], "NVDA")
        self.assertEqual(brief["runtime_min"], 17.2)
        self.assertIn("bombshell in Senate testimony", brief["hook_excerpt"])
        self.assertNotIn("Stumbled retake", brief["hook_excerpt"])
        self.assertNotIn("Body section starts here", brief["hook_excerpt"])
        self.assertIn("[OPENING & THESIS]", brief["script_excerpt"])
        self.assertIn("[CLOSING VERDICT & TAKEAWAY]", brief["script_excerpt"])

    def test_recommended_pick_pinned_first_and_settings_llm_inputs_present(self):
        """Verify each LLM's #1 recommended title pins first and Settings page exposes Claude/OpenAI/Gemini linking."""
        import cc_title_lab as tlab

        ti = tlab.classify_ticker_strategy("SOFI")
        raw = [
            {"title": "SoFi Stock Just DROPPED 20%... Here's What I'm BUYING", "thumbnail_hook": "20% DROP", "angle_type": "personal_stake", "mechanism": "Skin-in-Game", "why_tevis": "Strong CTR", "recommended": False},
            {"title": "SoFi Earnings SURPRISE Coming... (Watch Before Tuesday)", "thumbnail_hook": "WATCH TUESDAY", "angle_type": "urgency_tension", "mechanism": "Urgency", "why_tevis": "LLM top pick", "recommended": True},
        ]
        norm = tlab._normalize_contender_titles(raw, "SOFI", ti, "claude")
        self.assertTrue(norm[0]["recommended"], "LLM #1 recommended title must stay pinned first")
        self.assertIn("Watch Before Tuesday", norm[0]["title"])
        self.assertEqual(sum(1 for x in norm if x["recommended"]), 1)

        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for token in ("settingsTlClaudeKey", "settingsTlOpenaiKey", "settingsTlGeminiKey", "settingsTestTitleLabLLMs"):
            self.assertIn(token, html, f"Settings page missing {token}")

    def test_pipeline_stage_automation_and_dual_upload_checklist(self):
        """Verify Kanban checklist auto-advances stages, ingests uploaded ChatGPT script/Phase 3 folder, and syncs Published."""
        import cc_pipeline as pipe
        import clipcutter as cc

        cc.init_db()
        # Test forward-only automation rules
        cl = {k["key"]: {"done": False} for k in pipe.CHECKLIST_SPEC}
        cl["research"]["done"] = True
        self.assertEqual(pipe.compute_auto_stage("idea", cl, "research"), "scripting")
        cl["script"]["done"] = True
        self.assertEqual(pipe.compute_auto_stage("scripting", cl, "script"), "ready_to_record")
        cl["raw_video"]["done"] = True
        self.assertEqual(pipe.compute_auto_stage("ready_to_record", cl, "raw_video"), "editing")
        cl["roughcut_export"]["done"] = True
        self.assertEqual(pipe.compute_auto_stage("editing", cl, "roughcut_export"), "packaging")
        # Published stays published
        self.assertEqual(pipe.compute_auto_stage("published", cl, "script"), "published")

        # Verify uploaded doc text extraction & Phase 3 folder asset scan
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            doc = tdp / "chatgpt_script.txt"
            doc.write_text("Nvidia Q4 breakdown. Without further ado, let's get into the news.", encoding="utf-8")
            self.assertIn("Nvidia Q4 breakdown", pipe.extract_text_from_uploaded_doc(str(doc)))
            p3 = tdp / "Phase3_Folder"
            p3.mkdir()
            (p3 / "01_slide.png").write_bytes(b"png")
            (p3 / "02_chart.png").write_bytes(b"png")
            (p3 / "Visual_Map.json").write_text("{}", encoding="utf-8")
            scan = pipe.scan_phase3_folder_summary(str(p3))
            self.assertTrue(scan["exists"])
            self.assertEqual(scan["asset_count"], 2)
            self.assertTrue(scan["has_visual_map"])

        # Verify /api/pipeline/meta & /api/title-lab/status expose canonical stages
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        rm = client.get("/api/pipeline/meta")
        self.assertEqual(rm.status_code, 200)
        self.assertEqual(len(rm.get_json()["checklist_spec"]), 7)
        rs = client.get("/api/title-lab/status")
        self.assertEqual(rs.status_code, 200)
        for rc_item in rs.get_json().get("roughcut_jobs", []):
            self.assertIn(rc_item.get("stage"), pipe.VALID_STAGES)
        rp = client.get("/api/producer/projects")
        self.assertEqual(rp.status_code, 200, rp.get_data(as_text=True))
        for proj in rp.get_json().get("projects", []):
            self.assertIn(proj.get("stage"), pipe.VALID_STAGES)
            self.assertEqual(proj.get("checklist_total"), 7)

    def test_studio_unified_cards_and_calendar_date_sync(self):
        """Verify unified Studio Calendar/Board cards can be created on a day, rescheduled, and cleaned up."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        created = client.post(
            "/api/pipeline/cards",
            json={
                "ticker": "QATEST",
                "title": "QA Unified Studio Card",
                "target_date": "2026-12-10",
                "stage": "idea",
                "tags": ["Tier 1 Core"],
            },
        )
        self.assertEqual(created.status_code, 200, created.get_data(as_text=True))
        proj = created.get_json()["project"]
        pid = proj["id"]
        try:
            self.assertEqual(proj["ticker"], "QATEST")
            self.assertEqual(proj["target_date"], "2026-12-10")
            self.assertEqual(proj["stage"], "idea")
            self.assertIn("Tier 1 Core", proj["tags"])
            self.assertEqual(proj["checklist_done"], 0, "Blank placeholder card must start at 0/7 with zero LLM calls")
            self.assertFalse(proj.get("busy"), "Blank placeholder card must never auto-trigger an LLM run")
            self.assertTrue(proj.get("sponsors", {}).get("kalshi"), "Kalshi sponsor must default ON for all new cards")
            self.assertEqual(client.get("/api/ticker-logo/CRYPTO").status_code, 404)

            # Reschedule to another day, advance stage, and save plain notes (no LLM run)
            upd = client.put(
                f"/api/pipeline/projects/{pid}",
                json={
                    "target_date": "2026-12-12",
                    "stage": "scripting",
                    "pitch_text": "Plain ChatGPT notes saved directly on card.",
                },
            )
            self.assertEqual(upd.status_code, 200, upd.get_data(as_text=True))
            up_proj = upd.get_json()["project"]
            self.assertEqual(up_proj["target_date"], "2026-12-12")
            self.assertEqual(up_proj["stage"], "scripting")
            self.assertIn("Plain ChatGPT notes", up_proj["pitch_text"])
            # Moving stage forward from idea -> scripting cascades step 1 (research) as auto-done
            self.assertEqual(up_proj["checklist_done"], 1)
            self.assertTrue(up_proj["checklist"]["research"]["done"])
            self.assertEqual(up_proj["checklist"]["research"]["source"], "auto")
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_cascading_prior_step_completion_and_stage_sync(self):
        """Verify completing/uploading a later step cascades all prior steps & syncs stage cleanly."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        created = client.post(
            "/api/pipeline/cards",
            json={"ticker": "CASCQA", "title": "Cascade Automation QA", "stage": "idea"},
        )
        self.assertEqual(created.status_code, 200)
        pid = created.get_json()["project"]["id"]
        try:
            # 1. Upload/attach step 2 (script) -> should auto-complete step 1 (research) & move to ready_to_record
            with tempfile.TemporaryDirectory() as td:
                sfile = Path(td) / "chatgpt_script.txt"
                sfile.write_text("Intro hook and full script text here.", encoding="utf-8")
                r2 = client.post(
                    f"/api/pipeline/projects/{pid}/attach",
                    json={"key": "script", "path_or_url": str(sfile)},
                )
                self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
                d2 = r2.get_json()
                self.assertEqual(d2["auto_completed_keys"], ["research"])
                self.assertEqual(d2["stage"], "ready_to_record")
                p2 = d2["project"]
                self.assertEqual(p2["checklist_done"], 2)
                self.assertEqual(p2["checklist"]["research"]["source"], "auto")
                self.assertEqual(p2["checklist"]["script"]["source"], "upload")
                self.assertEqual(p2["checklist"]["script"]["label"], "chatgpt_script.txt")

            # 2. Complete step 4 (raw_video) -> should auto-complete step 3 (visuals), PRESERVE step 2's upload label, & move to editing
            r4 = client.post(
                f"/api/pipeline/projects/{pid}/attach",
                json={"key": "raw_video", "path_or_url": "https://drive.google.com/file/raw-recording"},
            )
            self.assertEqual(r4.status_code, 200, r4.get_data(as_text=True))
            d4 = r4.get_json()
            self.assertEqual(d4["auto_completed_keys"], ["visuals"])
            self.assertEqual(d4["stage"], "editing")
            p4 = d4["project"]
            self.assertEqual(p4["checklist_done"], 4)
            self.assertTrue(p4["checklist"]["visuals"]["done"])
            self.assertEqual(p4["checklist"]["visuals"]["source"], "auto")
            self.assertEqual(p4["checklist"]["script"]["source"], "upload")
            self.assertEqual(p4["checklist"]["script"]["label"], "chatgpt_script.txt")

            # 3. Uncheck step 4 -> stage should cleanly step back to ready_to_record (since steps 1-3 remain done)
            ru = client.post(
                f"/api/pipeline/projects/{pid}/checklist",
                json={"key": "raw_video", "done": False, "auto_advance": True},
            )
            self.assertEqual(ru.status_code, 200)
            self.assertEqual(ru.get_json()["stage"], "ready_to_record")
            self.assertEqual(ru.get_json()["project"]["checklist_done"], 3)

            # 4. Move stage directly to packaging -> should auto-complete steps 4 & 5 (5/7)
            rp = client.put(f"/api/pipeline/projects/{pid}", json={"stage": "packaging"})
            self.assertEqual(rp.status_code, 200)
            pp = rp.get_json()["project"]
            self.assertEqual(pp["stage"], "packaging")
            self.assertEqual(pp["checklist_done"], 5)
            self.assertTrue(pp["checklist"]["roughcut_export"]["done"])

            # 5. Move stage to scheduled -> everything finished & queued on YouTube (7/7)
            rsch = client.put(f"/api/pipeline/projects/{pid}", json={"stage": "scheduled"})
            self.assertEqual(rsch.status_code, 200)
            psch = rsch.get_json()["project"]
            self.assertEqual(psch["stage"], "scheduled")
            self.assertEqual(psch["checklist_done"], 7)
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_phase3_folder_script_auto_discovery_and_open_pdf(self):
        """Verify linking a Phase 3 folder auto-discovers Script PDF or Script text/md and populates has_script_source."""
        import cc_pipeline as pipe
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()

        with tempfile.TemporaryDirectory() as td:
            # Case A: Phase 3 folder containing a Script PDF + CONTACT_SHEET.pdf + slides
            f_pdf = Path(td) / "NBIS_Phase3_With_PDF"
            (f_pdf / "02_Script").mkdir(parents=True)
            (f_pdf / "02_Script" / "NBIS_Recording_Script.pdf").write_bytes(b"%PDF-1.4 dummy script pdf")
            (f_pdf / "CONTACT_SHEET.pdf").write_bytes(b"%PDF-1.4 contact sheet")
            (f_pdf / "01_slide.png").write_bytes(b"png")
            found_a = pipe.find_script_in_phase3_folder(str(f_pdf))
            self.assertTrue(found_a["pdf_path"].endswith("NBIS_Recording_Script.pdf"))

            # Case B: Phase 3 folder containing only a script .md + YouTube_Description.txt + Visual_Map.json
            f_doc = Path(td) / "SOFI_Phase3_With_MD"
            f_doc.mkdir(parents=True)
            (f_doc / "YouTube_Description.txt").write_text("Sponsor links and description text only.", encoding="utf-8")
            (f_doc / "SOFI_Recording_Script.md").write_text("Full spoken script for SoFi video. " * 40, encoding="utf-8")
            (f_doc / "Visual_Map.json").write_text("{}", encoding="utf-8")
            (f_doc / "01_slide.png").write_bytes(b"png")
            found_b = pipe.find_script_in_phase3_folder(str(f_doc))
            self.assertEqual(found_b["pdf_path"], "")
            self.assertTrue(found_b["doc_path"].endswith("SOFI_Recording_Script.md"))

            # Linking Case A folder to a fresh card auto-pulls the script PDF & marks has_script_source=True
            created = client.post("/api/pipeline/cards", json={"ticker": "PDFQA", "title": "PDF Auto Pull QA", "stage": "idea"})
            pid = created.get_json()["project"]["id"]
            try:
                att = client.post(
                    f"/api/pipeline/projects/{pid}/attach",
                    json={"key": "visuals", "path_or_url": str(f_pdf)},
                )
                self.assertEqual(att.status_code, 200, att.get_data(as_text=True))
                proj = att.get_json()["project"]
                self.assertTrue(proj["has_script_source"])
                self.assertTrue(proj["pdf_path"].endswith("NBIS_Recording_Script.pdf"))
                self.assertEqual(proj["checklist"]["script"]["label"], "NBIS_Recording_Script.pdf")
                self.assertEqual(proj["stage"], "ready_to_record")
            finally:
                client.delete(f"/api/producer/projects/{pid}")

    def test_card_roughcut_connection_inline_and_prefill(self):
        """Verify staging raw video inside a card + starting Rough Cut (inline or via prefill) links Phase 3 & advances stage."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()

        with tempfile.TemporaryDirectory() as td:
            p3 = Path(td) / "NBIS_Phase3_QA"
            p3.mkdir(parents=True)
            (p3 / "01_slide.png").write_bytes(b"png")
            (p3 / "NBIS_Recording_Script.md").write_text("Full recording script for NBIS. " * 30, encoding="utf-8")
            raw_vid = Path(td) / "NBIS_Raw_Take.mp4"
            raw_vid.write_bytes(b"ftypisom")

            # Flow A: Stage raw video inside card -> start Rough Cut inline (auto-inherits Phase 3 + staged video)
            c1 = client.post("/api/pipeline/cards", json={"ticker": "RCQA", "title": "Inline RC Test", "stage": "idea"})
            pid1 = c1.get_json()["project"]["id"]
            job1 = ""
            try:
                client.post(f"/api/pipeline/projects/{pid1}/attach", json={"key": "visuals", "path_or_url": str(p3)})
                staged = client.post(
                    f"/api/pipeline/projects/{pid1}/attach",
                    json={"key": "raw_video", "path_or_url": str(raw_vid), "stage_only": True},
                )
                self.assertEqual(staged.status_code, 200)
                st_proj = staged.get_json()["project"]
                # Staging video saves path without jumping out of ready_to_record prematurely
                self.assertEqual(st_proj["stage"], "ready_to_record")
                self.assertEqual(st_proj["checklist"]["raw_video"]["path_or_url"], str(raw_vid))

                started = client.post(
                    f"/api/producer/projects/{pid1}/attach-video",
                    json={"audio_sync_ms": 300, "skip_worker": True},
                )
                self.assertEqual(started.status_code, 200, started.get_data(as_text=True))
                sdata = started.get_json()
                job1 = sdata["job_id"]
                self.assertEqual(sdata["project"]["stage"], "editing")
                self.assertEqual(sdata["project"]["roughcut_job_id"], job1)
                self.assertTrue(sdata["project"]["checklist"]["raw_video"]["done"])

                # Verify Rough Cut job inherited Phase 3 folder + exposes linked_project back to card
                jres = client.get(f"/api/roughcut/jobs/{job1}")
                self.assertEqual(jres.status_code, 200)
                jdata = jres.get_json()
                self.assertTrue(jdata["package_dir"].endswith("NBIS_Phase3_QA"))
                self.assertEqual(jdata["linked_project"]["id"], pid1)
                self.assertEqual(jdata["linked_project"]["ticker"], "RCQA")
            finally:
                if job1:
                    client.delete(f"/api/roughcut/jobs/{job1}")
                client.delete(f"/api/producer/projects/{pid1}")

            # Flow B: Start Rough Cut from Rough Cut tab pre-filled with producer_project_id
            c2 = client.post("/api/pipeline/cards", json={"ticker": "RCQA2", "title": "Prefill RC Test", "stage": "idea"})
            pid2 = c2.get_json()["project"]["id"]
            job2 = ""
            try:
                client.post(f"/api/pipeline/projects/{pid2}/attach", json={"key": "visuals", "path_or_url": str(p3)})
                r2 = client.post(
                    "/api/roughcut/jobs",
                    json={"video_path": str(raw_vid), "producer_project_id": pid2, "skip_worker": True},
                )
                self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
                d2 = r2.get_json()
                job2 = d2["job_id"]
                self.assertEqual(d2["project"]["stage"], "editing")
                self.assertEqual(d2["project"]["roughcut_job_id"], job2)
                j2 = client.get(f"/api/roughcut/jobs/{job2}").get_json()
                self.assertTrue(j2["package_dir"].endswith("NBIS_Phase3_QA"))
                self.assertEqual(j2["linked_project"]["id"], pid2)
            finally:
                if job2:
                    client.delete(f"/api/roughcut/jobs/{job2}")
                client.delete(f"/api/producer/projects/{pid2}")

    def test_intra_unit_split_and_surviving_repeat_audit(self):
        """Verify intra-unit restart splitting, Pass 2 Surviving-Cut Repetition Hunter (high + possible), and Take Selector surfacing."""
        from unittest.mock import patch
        import numpy as np
        import cc_llm_editor as llm_ed
        import cc_roughcut as rc

        # 1. Intra-unit 2-word restart with 0.16s micro-pause MUST split into 2 units
        words_restart = [
            {"word": "Nvidia's", "start": 1.00, "end": 1.30},
            {"word": "margins", "start": 1.32, "end": 1.65},
            {"word": "were", "start": 1.67, "end": 1.85},
            {"word": "Nvidia's", "start": 2.02, "end": 2.35},  # 0.17s micro-pause + repeated 2-word content start
            {"word": "margins", "start": 2.37, "end": 2.70},
            {"word": "jumped", "start": 2.72, "end": 3.05},
            {"word": "to", "start": 3.07, "end": 3.20},
            {"word": "75%", "start": 3.22, "end": 3.60},
        ]
        # Legitimate idiom ("year over year") MUST NOT be split
        words_idiom = [
            {"word": "Revenue", "start": 5.00, "end": 5.30},
            {"word": "grew", "start": 5.32, "end": 5.55},
            {"word": "year", "start": 5.57, "end": 5.80},
            {"word": "over", "start": 5.82, "end": 6.00},
            {"word": "year", "start": 6.16, "end": 6.40},
            {"word": "rapidly.", "start": 6.42, "end": 6.80},
        ]
        db = np.full(1000, -20.0, dtype=np.float32)
        built = rc._build_units(
            [{"id": 0, "words": words_restart}, {"id": 1, "words": words_idiom}],
            db,
            speech_lvl=-18.0,
        )
        texts = [u["text"] for u in built]
        self.assertEqual(len(built), 3, f"Expected 3 units (2 split restart + 1 unsplit idiom), got: {texts}")
        self.assertEqual(texts[0], "Nvidia's margins were")
        self.assertTrue(texts[1].startswith("Nvidia's margins jumped"))
        self.assertIn("year over year", texts[2])

        # 2. Pass 2 Surviving-Cut Repetition Hunter: high-confidence multi-sentence redo + possible repeat + list guard
        units = [
            {"uid": 0, "chunk_id": 0, "start": 0.0, "end": 3.0, "text": "Today we are breaking down Nebius Group.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 1, "chunk_id": 1, "start": 4.0, "end": 7.0, "text": "Their GPU cluster capacity is scaling rapidly.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 2, "chunk_id": 2, "start": 7.3, "end": 10.0, "text": "Wait hold on let me say that better.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 3, "chunk_id": 3, "start": 11.2, "end": 15.0, "text": "Nebius is scaling GPU cluster capacity faster than almost anyone.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 4, "chunk_id": 4, "start": 18.0, "end": 21.0, "text": "Valuation still looks cheap relative to forward backlog.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 5, "chunk_id": 5, "start": 25.0, "end": 28.5, "text": "When you compare the stock price to contracted backlog it trades at a discount.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 6, "chunk_id": 6, "start": 32.0, "end": 35.0, "text": "Number one is the earnings growth.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
            {"uid": 7, "chunk_id": 7, "start": 35.5, "end": 38.5, "text": "And number two is the multiple investors pay.", "keep": True, "auto_keep": True, "cut_category": "", "cut_reason": "", "words": []},
        ]
        mock_json = json.dumps({
            "findings": [
                {
                    "earlier_uids": [1, 2],
                    "kept_uids": [3],
                    "confidence": "high",
                    "kind": "bridged_retake",
                    "reason": "Redid GPU capacity line after verbal reset 'Wait hold on'",
                },
                {
                    "earlier_uids": [4],
                    "kept_uids": [5],
                    "confidence": "possible",
                    "kind": "paraphrased_repeat",
                    "reason": "Restates the same cheap-vs-backlog point 4s later",
                },
                {
                    "earlier_uids": [6],
                    "kept_uids": [7],
                    "confidence": "high",
                    "kind": "retake",
                    "reason": "Should be blocked by sequential continuation guard",
                },
            ]
        })
        with patch.object(llm_ed, "_call_provider_custom", return_value=mock_json):
            changed, clusters, note = llm_ed.audit_surviving_repetitions_with_ai(
                units,
                script_text="Nebius GPU scaling and backlog valuation.",
                provider="gemini",
                api_key="dummy-key",
            )
        self.assertTrue(changed)
        # Bridged retake [1, 2] MUST be cut
        self.assertFalse(units[1]["keep"])
        self.assertFalse(units[2]["keep"])
        self.assertTrue(units[3]["keep"])
        # Possible repeat [4] MUST remain kept=True (safe review!)
        self.assertTrue(units[4]["keep"])
        self.assertTrue(units[5]["keep"])
        # Numbered list [6] & [7] MUST be protected (both kept=True!)
        self.assertTrue(units[6]["keep"])
        self.assertTrue(units[7]["keep"])
        self.assertEqual(len(clusters), 2)

        # 3. Pre-Vet Take Selector surfaces BOTH high-confidence catch & safe Possible Repeat card
        pv = rc.extract_prevet_data(
            units,
            np.full(4000, -25.0, dtype=np.float32),
            {"energy_thresh_db": -40.0, "ai_repeat_clusters": clusters},
            duration=40.0,
            ai_repeat_clusters=clusters,
        )
        self.assertEqual(pv["possible_repeat_count"], 1)
        poss = [c for c in pv["take_clusters"] if c.get("ai_confidence") == "possible"]
        self.assertEqual(len(poss), 1)
        self.assertTrue(all(t["checked"] for t in poss[0]["takes"]))

    def test_a_scrap_of_a_sentence_is_never_a_take(self):
        import numpy as np

        def cards(*earlier_end):
            units = [{"uid": i, "start": a, "end": b, "text": t, "keep": k, "cut_category": "" if k else "retake"} for i, (a, b, t, k) in enumerate((
                (0.0, 4.0, "SpaceX alone is a very large customer for them this year.", True),
                (5.0, *earlier_end, "will be able to make a profit.", False),
                (9.0, 12.1, "would roughly account for 34% of NVIDIA's revenue.", True)))]
            found = [{"earlier_uids": [1], "kept_uids": [2], "confidence": "high", "kind": "retake", "reason": "Redone"}]
            pv = rc.extract_prevet_data(units, np.full(2000, -25.0, dtype=np.float32), {"energy_thresh_db": -40.0}, duration=20.0, ai_repeat_clusters=found)
            return len(pv["take_clusters"]), pv["auto_stumble_count"]
        self.assertEqual(cards(5.135)[0], 0)
        self.assertGreaterEqual(cards(5.135)[1], 1, "it still counts as a stumble that was cut")
        self.assertEqual(cards(5.9)[0], 0)
        self.assertEqual(cards(7.4)[0], 1)

    def test_packaging_save_never_auto_publishes_and_manual_schedule_works(self):
        """Verify saving/copying Packaging description keeps stage in packaging (never auto-published) until manually scheduled."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        created = client.post("/api/pipeline/cards", json={"ticker": "PKGQA", "title": "Packaging Stage QA", "stage": "packaging"})
        pid = created.get_json()["project"]["id"]
        try:
            # 1. Default save/copy in Packaging Studio MUST stay in packaging (NEVER jump to published!)
            r1 = client.post(
                f"/api/producer/projects/{pid}/finalize",
                json={"selected_title_idx": 0, "desc_intro": "Test intro paragraph.", "hashtags": "#NVDA", "fiscal": True, "kalshi": True},
            )
            self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
            p1 = r1.get_json()["project"]
            self.assertEqual(p1["stage"], "packaging", "Saving/copying description in Packaging must NEVER auto-mark Published!")
            self.assertNotEqual(p1["status"], "published")

            # 2. Explicit manual Continue -> Scheduled advances stage cleanly to scheduled
            r2 = client.post(
                f"/api/producer/projects/{pid}/finalize",
                json={"selected_title_idx": 0, "desc_intro": "Test intro paragraph.", "hashtags": "#NVDA", "target_stage": "scheduled"},
            )
            self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
            p2 = r2.get_json()["project"]
            self.assertEqual(p2["stage"], "scheduled")

            # 3. Manual status dropdown can always switch back to packaging or editing
            r3 = client.put(f"/api/pipeline/projects/{pid}", json={"stage": "packaging"})
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.get_json()["project"]["stage"], "packaging")
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_a_card_can_be_scheduled_before_it_has_a_description(self):
        """It used to fail with 'list index out of range', and wrote the files into the app's own folder."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        pid = client.post("/api/pipeline/cards", json={"ticker": "NODESC", "title": "No description yet"}).get_json()["project"]["id"]
        try:
            res = client.post(f"/api/producer/projects/{pid}/finalize", json={"desc_intro": "", "hashtags": "", "target_stage": "scheduled"})
            self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
            self.assertEqual(res.get_json()["project"]["stage"], "scheduled")
            self.assertEqual(res.get_json()["desc_path"], "")
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_title_lab_anti_anchoring_no_draft_title_leak(self):
        """Verify Title Lab never leaks pre-written draft YouTube titles into the LLM prompt when script/hook exists."""
        import cc_title_lab as tlab
        import clipcutter as cc

        # 1. Draft-title detector catches clickbait titles & allows neutral subjects
        leaked = "Nebius Just REVEALED Its $45B Plan... But There's a CATCH (NBIS)"
        self.assertTrue(tlab._looks_like_draft_title(leaked, "NBIS"))
        self.assertTrue(tlab._looks_like_draft_title("SOFI Stock COLLAPSED — Here's Why!", "SOFI"))
        self.assertFalse(tlab._looks_like_draft_title("Nebius AI cloud buildout and capital structure breakdown", "NBIS"))

        hook = (
            "Arkady Volozh sat down and laid out how Nebius plans to scale power and GPU clusters across "
            "three new regions, while Wall Street is still debating the convertible debt dilution."
        )
        script = hook + "\n\n" + ("Detailed unit economics, contracted backlog, power grid bottlenecks, and margin math. " * 10)

        # 2. Prompt builder strips a leaked draft title completely when hook/script context is present
        p_stripped = tlab.build_title_race_prompt(
            topic=leaked,
            ticker="NBIS",
            hook_excerpt=hook,
            script_excerpt=script,
        )
        self.assertNotIn("Nebius Just REVEALED", p_stripped)
        self.assertNotIn("But There's a CATCH", p_stripped)
        self.assertIn("ORIGINAL ANGLES ONLY (ZERO ANCHORING)", p_stripped)
        self.assertIn("Arkady Volozh", p_stripped)

        # 3. Prompt builder works cleanly when topic is blank (normal unbiased mode)
        p_blank = tlab.build_title_race_prompt(
            topic="",
            ticker="NBIS",
            hook_excerpt=hook,
            script_excerpt=script,
        )
        self.assertNotIn("Topic / Core Thesis:", p_blank)
        self.assertNotIn("Subject Note", p_blank)
        self.assertIn("Primary Ticker / Category: NBIS", p_blank)

        # 4. prepare_title_race keeps a clean display topic for DB history while keeping prompt unbiased
        prep = tlab.prepare_title_race(
            topic="",
            ticker="NBIS",
            hook_excerpt=hook,
            script_excerpt=script,
        )
        self.assertTrue(prep["initial_race"]["topic"].startswith("NBIS"))
        self.assertNotIn("Topic / Core Thesis:", prep["prompt"])

        # 5. Flask /api/title-lab/load-source & /api/title-lab/preview-prompt never leak project.title
        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        created = client.post(
            "/api/pipeline/cards",
            json={"ticker": "NBIS", "title": leaked, "stage": "packaging"},
        )
        pid = created.get_json()["project"]["id"]
        try:
            with cc.with_db() as conn:
                conn.execute("UPDATE producer_projects SET script_text = ? WHERE id = ?", (script, pid))
                conn.commit()
            loaded = client.post("/api/title-lab/load-source", json={"project_id": pid})
            self.assertEqual(loaded.status_code, 200, loaded.get_data(as_text=True))
            ldata = loaded.get_json()
            self.assertEqual(ldata["topic"], "", "load-source must leave topic blank when script/hook is attached!")
            self.assertIn("Arkady Volozh", ldata["hook_excerpt"])

            prev = client.post(
                "/api/title-lab/preview-prompt",
                json={
                    "topic": ldata["topic"],
                    "ticker": ldata["ticker"],
                    "hook_excerpt": ldata["hook_excerpt"],
                    "script_excerpt": ldata["script_excerpt"],
                },
            )
            self.assertEqual(prev.status_code, 200)
            prompt_txt = prev.get_json()["prompt"]
            self.assertNotIn("Nebius Just REVEALED", prompt_txt)
            self.assertNotIn("But There's a CATCH", prompt_txt)
            self.assertIn("ORIGINAL ANGLES ONLY (ZERO ANCHORING)", prompt_txt)
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_motion_crash_safe_atomic_resume_and_pause(self):
        """Verify atomic .rendering writes, disk recovery after crash/restart, Resume skipping cached clips, and Pause/Cancel."""
        import shutil
        import subprocess
        import threading
        from unittest.mock import patch
        import cc_motion as mot
        import clipcutter as cc

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "motion"
            out_dir.mkdir(parents=True, exist_ok=True)

            # Generate a tiny valid 2-second MP4 fixture (>20KB) via ffmpeg testsrc2
            fixture_mp4 = Path(td) / "valid_2s.mp4"
            ff = subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(fixture_mp4),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(ff.returncode, 0, ff.stderr)
            self.assertGreater(fixture_mp4.stat().st_size, 15_000)

            c1 = {"id": "c1", "template": "stat_hero", "label": "Cue 1", "enabled": True, "duration_sec": 5.5, "status": "rendering", "props": {"statNumber": "45", "suffix": "B"}}
            c2 = {"id": "c2", "template": "stat_hero", "label": "Cue 2", "enabled": True, "duration_sec": 5.5, "status": "rendered", "props": {"statNumber": "19", "suffix": "mo"}}
            c3 = {"id": "c3", "template": "stat_hero", "label": "Cue 3", "enabled": True, "duration_sec": 5.5, "status": "rendering", "props": {"statNumber": "4", "suffix": "x"}}

            p1, h1, _ = mot.expected_cue_output_path(c1, out_dir)
            p2, h2, _ = mot.expected_cue_output_path(c2, out_dir)
            p3, h3, _ = mot.expected_cue_output_path(c3, out_dir)

            # Simulate crash artifacts:
            # - c1 finished on disk before DB saved render_hash (should auto-recover!)
            shutil.copy2(fixture_mp4, p1)
            # - c2 has a corrupt/truncated file (>10KB garbage) marked rendered (should auto-invalidate!)
            p2.write_bytes(b"\x00" * 25_000)
            c2["rendered_path"] = str(p2)
            c2["render_hash"] = h2
            # - c3 was mid-render with a leftover .rendering.mp4 temp file (should clean temp & reset to planned!)
            stale_tmp1 = p3.with_name(f"{p3.stem}.rendering.mp4")
            stale_tmp1.write_bytes(b"partial")
            stale_tmp2 = out_dir / "leftover.hevc_tmp.mov"
            stale_tmp2.write_bytes(b"partial")

            summary = mot.reconcile_motion_cues_with_disk([c1, c2, c3], out_dir, is_running=False, verify_probe=True)
            self.assertEqual(summary["cleaned_tmp_count"], 2)
            self.assertFalse(stale_tmp1.exists())
            self.assertFalse(stale_tmp2.exists())
            self.assertEqual(c1["status"], "rendered")
            self.assertEqual(c1["render_hash"], h1)
            self.assertEqual(c2["status"], "planned")
            self.assertFalse(p2.exists(), "Corrupt truncated clip must be removed so it re-renders cleanly")
            self.assertEqual(c3["status"], "planned")
            self.assertEqual(summary["rendered_count"], 1)
            self.assertEqual(summary["remaining_count"], 2)

            # Now test Resume + atomic .rendering target + Pause after c2 (skipping c1, pausing before c3)
            rendered_targets = []
            progress_events = []
            cancel_ev = threading.Event()

            real_popen = subprocess.Popen
            real_run = subprocess.run

            class _FakePopen:
                def __init__(self, cmd, **kwargs):
                    target = Path(cmd[cmd.index("DynamicMotionClip") + 1])
                    rendered_targets.append(target)
                    shutil.copy2(fixture_mp4, target)
                    self.returncode = 0
                    self.pid = 999999
                    # Trigger pause right after c2 finishes so c3 is skipped cleanly
                    cancel_ev.set()

                def poll(self):
                    return 0

                def communicate(self, timeout=None):
                    return ("", "")

            def _selective_popen(cmd, *args, **kwargs):
                if cmd and "DynamicMotionClip" in cmd:
                    return _FakePopen(cmd, **kwargs)
                return real_popen(cmd, *args, **kwargs)

            def _selective_run(cmd, *args, **kwargs):
                if cmd and cmd[0] == "ffprobe":
                    return real_run(cmd, *args, **kwargs)
                return subprocess.CompletedProcess(cmd, 1, "", "")

            with patch.object(mot, "find_motion_engine_dir", return_value=Path(td)), \
                 patch.object(mot, "_build_remotion_runtime", return_value=(["echo"], {})), \
                 patch.object(mot.subprocess, "run", side_effect=_selective_run), \
                 patch.object(mot.subprocess, "Popen", side_effect=_selective_popen), \
                 patch.object(mot, "append_opaque_tail_handle", return_value=True):
                res = mot.render_motion_cues_batch(
                    [c1, c2, c3],
                    out_dir,
                    progress_cb=lambda d, t, m: progress_events.append((d, t, m)),
                    cancel_event=cancel_ev,
                )

            # c1 was cached -> skipped; c2 rendered atomically via .rendering.mp4 -> promoted to p2; c3 paused!
            self.assertEqual(len(rendered_targets), 1, f"Expected only c2 to render, got {rendered_targets}")
            self.assertIn(".rendering.", rendered_targets[0].name, "Must render to atomic .rendering temp file first!")
            self.assertTrue(p2.is_file(), "c2 must be atomically promoted to canonical output file")
            self.assertFalse(rendered_targets[0].exists(), "Temp .rendering file must not remain after promotion")
            self.assertEqual(res[0]["status"], "rendered")
            self.assertEqual(res[1]["status"], "rendered")
            self.assertEqual(res[2]["status"], "planned")
            # Progress MUST resume at done=1 (not 0!)
            self.assertTrue(progress_events and progress_events[0][0] == 1, f"Expected resume to start at done=1, got {progress_events}")

            # Verify Flask cancel endpoint + index.html UI wiring
            cc.init_db()
            client = cc.app.test_client()
            resp = client.post("/api/roughcut/jobs/nonexistent_qa/motion/cancel")
            self.assertEqual(resp.status_code, 200)
            html = (ROOT / "index.html").read_text(encoding="utf-8")
            self.assertIn("Resume Render (", html)
            self.assertIn("pvMotionCancelRender", html)
            self.assertIn("Progress Saved:", html)

    def test_motion_still_png_extraction_and_download_endpoint(self):
        """Verify 1920x1080 PNG still extraction (including prior-version rendered slides) & ?download=1 endpoint."""
        import shutil
        import subprocess
        import uuid
        import cc_motion as mot
        import clipcutter as cc

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "motion"
            out_dir.mkdir(parents=True, exist_ok=True)
            # Create a real 1920x1080 2-second MP4 stored under a prior-version hash filename
            legacy_mp4 = out_dir / "m_nbis_slide1_stat_hero_oldhash999999.mp4"
            ff = subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(legacy_mp4),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(ff.returncode, 0, ff.stderr)

            cue = {
                "id": "m_nbis_slide1",
                "template": "stat_hero",
                "label": "Nebius $45B Capex Plan",
                "enabled": True,
                "duration_sec": 6.0,
                "status": "planned",
                "props": {"statNumber": "45", "suffix": "B"},
            }
            # 1. Disk reconciliation preserves preview availability even across cache version bumps
            mot.reconcile_motion_cues_with_disk([cue], out_dir, is_running=False, verify_probe=False)
            self.assertTrue(cue.get("has_preview"), "Prior-version rendered clip must remain previewable!")

            # 2. Extract 1920x1080 PNG still & verify PNG magic header + caching
            still = mot.extract_motion_cue_still_png(cue, out_dir)
            self.assertIsNotNone(still)
            self.assertTrue(still.is_file())
            raw = still.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), "Extracted still must be a valid PNG image")
            self.assertGreater(len(raw), 5_000)

            # 3. Verify Flask /motion/still/<cue_id> + ?download=1 attachment header & UI wiring
            cc.init_db()
            client = cc.app.test_client()
            jid = "qa_still_" + uuid.uuid4().hex[:8]
            job_mdir = cc.ROUGHCUT_CACHE_DIR / jid / "motion"
            job_mdir.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(legacy_mp4, job_mdir / legacy_mp4.name)
                with cc.with_db() as conn:
                    conn.execute(
                        "INSERT INTO roughcut_jobs (id, video_path, video_filename, status, motion_json) VALUES (?, ?, ?, ?, ?)",
                        (jid, "/tmp/nbis.mp4", "769 - nbis.mp4", "ready", json.dumps({"cues": [cue]})),
                    )
                    conn.commit()
                r_img = client.get(f"/api/roughcut/jobs/{jid}/motion/still/m_nbis_slide1")
                self.assertEqual(r_img.status_code, 200)
                self.assertEqual(r_img.mimetype, "image/png")
                self.assertTrue(r_img.data.startswith(b"\x89PNG"))

                r_dl = client.get(f"/api/roughcut/jobs/{jid}/motion/still/m_nbis_slide1?download=1")
                self.assertEqual(r_dl.status_code, 200)
                cd = r_dl.headers.get("Content-Disposition") or ""
                self.assertIn("attachment", cd.lower())
                self.assertIn("Nebius_45B_Capex_Plan.png", cd)
            finally:
                with cc.with_db() as conn:
                    conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
                    conn.commit()
                shutil.rmtree(cc.ROUGHCUT_CACHE_DIR / jid, ignore_errors=True)

            html = (ROOT / "index.html").read_text(encoding="utf-8")
            self.assertIn("rcOpenMotionLightbox", html)
            self.assertIn("Upgraded Slides &amp; AI Motion Graphics", html)
            self.assertIn("Download PNG", html)

    def test_option_a_persistent_batch_worker_syntax_and_wiring(self):
        """Verify Option A persistent Remotion batch worker (batch_render.mjs) syntax, concurrency tuning, and Node command wiring."""
        import subprocess
        import cc_motion as mot

        worker_js = ROOT / "motion_engine" / "batch_render.mjs"
        self.assertTrue(worker_js.is_file(), "motion_engine/batch_render.mjs must exist")
        chk = subprocess.run(["node", "--check", str(worker_js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(chk.returncode, 0, f"batch_render.mjs syntax error: {chk.stderr}")

        conc = mot._optimal_remotion_concurrency()
        self.assertGreaterEqual(conc, 4)
        self.assertLessEqual(conc, 12)

        eng = ROOT / "motion_engine"
        base_cmd, _ = mot._build_remotion_runtime(eng)
        batch_cmd = mot._build_node_batch_cmd(eng, base_cmd, "/tmp/fake_bundle", conc)
        self.assertIsNotNone(batch_cmd, "Expected persistent batch_render.mjs command when @remotion/renderer is installed")
        self.assertTrue(any("batch_render.mjs" in a for a in batch_cmd))
        self.assertIn(f"--concurrency={conc}", batch_cmd)

    def test_scheduled_cards_auto_publish_when_date_arrives(self):
        """Verify scheduled cards auto-flip to published when target_date <= today while preserving non-scheduled & manual overrides."""
        from datetime import date, timedelta
        import cc_pipeline as pipe
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        today = date.today()
        today_iso = today.isoformat()
        tomorrow_iso = (today + timedelta(days=1)).isoformat()
        day_after_iso = (today + timedelta(days=2)).isoformat()

        c_sched = client.post("/api/pipeline/cards", json={"ticker": "APQA1", "title": "Scheduled Tomorrow", "stage": "scheduled", "target_date": tomorrow_iso}).get_json()["project"]["id"]
        c_pkg = client.post("/api/pipeline/cards", json={"ticker": "APQA2", "title": "Still In Packaging", "stage": "packaging", "target_date": today_iso}).get_json()["project"]["id"]
        c_nodate = client.post("/api/pipeline/cards", json={"ticker": "APQA3", "title": "Scheduled No Date", "stage": "scheduled", "target_date": ""}).get_json()["project"]["id"]
        test_scope = [c_sched, c_pkg, c_nodate]
        try:
            # 1. Today: tomorrow's scheduled card stays scheduled; packaging card due today stays packaging; undated scheduled stays scheduled
            flipped_today = pipe.auto_publish_due_scheduled(today_iso=today_iso, project_ids=test_scope)
            self.assertNotIn(c_sched, flipped_today)
            self.assertNotIn(c_pkg, flipped_today)
            self.assertNotIn(c_nodate, flipped_today)
            self.assertEqual(cc.prod.get_project(c_sched)["stage"], "scheduled")
            self.assertEqual(cc.prod.get_project(c_pkg)["stage"], "packaging")

            # 2. Tomorrow arrives: scheduled card auto-flips to published, while packaging & undated stay untouched!
            flipped_tmrw = pipe.auto_publish_due_scheduled(today_iso=tomorrow_iso, project_ids=test_scope)
            self.assertIn(c_sched, flipped_tmrw)
            self.assertNotIn(c_pkg, flipped_tmrw)
            self.assertNotIn(c_nodate, flipped_tmrw)
            self.assertEqual(cc.prod.get_project(c_sched)["stage"], "published")
            self.assertEqual(cc.prod.get_project(c_sched)["status"], "published")
            self.assertEqual(cc.prod.get_project(c_pkg)["stage"], "packaging")
            self.assertEqual(cc.prod.get_project(c_nodate)["stage"], "scheduled")

            # 3. Manual override safety: flipping a due card back to scheduled today pauses auto-publish for today only
            client.put(f"/api/pipeline/projects/{c_sched}", json={"target_date": today_iso, "stage": "scheduled"})
            self.assertEqual(cc.prod.get_project(c_sched)["stage"], "scheduled")
            # Calling GET /api/producer/projects today must NOT fight the manual override
            client.get("/api/producer/projects")
            self.assertEqual(cc.prod.get_project(c_sched)["stage"], "scheduled")
            # Next calendar day, auto-publish resumes cleanly!
            flipped_next = pipe.auto_publish_due_scheduled(today_iso=day_after_iso, project_ids=test_scope)
            self.assertIn(c_sched, flipped_next)
            self.assertEqual(cc.prod.get_project(c_sched)["stage"], "published")
        finally:
            for pid in (c_sched, c_pkg, c_nodate):
                client.delete(f"/api/producer/projects/{pid}")

    def test_dynamic_content_tiers_config_and_quota_extrapolation(self):
        """Verify customizable Content Tiers, dynamic ticker classification, Title Lab sync, and Weekly -> Monthly (x4) quota extrapolation."""
        from unittest.mock import patch
        import cc_config as cfg_mod
        import cc_planner as plan_mod
        import cc_title_lab as tl_mod
        import clipcutter as cc

        defaults = cfg_mod.get_default_content_tiers()
        self.assertEqual(len(defaults), 4)
        self.assertEqual([t["id"] for t in defaults], ["tier1", "tier2", "tier3", "news"])
        self.assertEqual([t["weekly_target"] for t in defaults], [3, 2, 1, 1])

        # Ticker matching against defaults: exact + multi-word + unlisted catch-all
        self.assertEqual(cfg_mod.classify_ticker_to_tier("nbis", defaults)["id"], "tier1")
        self.assertEqual(cfg_mod.classify_ticker_to_tier("MU", defaults)["id"], "tier2")
        self.assertEqual(cfg_mod.classify_ticker_to_tier("CRYPTO", defaults)["id"], "tier3")
        self.assertEqual(cfg_mod.classify_ticker_to_tier("MACRO NEWS", defaults)["id"], "tier3")
        self.assertEqual(cfg_mod.classify_ticker_to_tier("PLTR", defaults)["id"], "news")

        # Custom tiers normalization & Title Lab sync (promoting PLTR -> Tier 1)
        custom_tiers = cfg_mod.normalize_content_tiers([
            {"id": "tier1", "name": "Tier 1 · Core", "color": "emerald", "weekly_target": 4, "tickers": ["sofi", "pltr", "SOFI"], "is_catchall": False},
            {"id": "news", "name": "Breaking News", "color": "sky", "weekly_target": 2, "tickers": [], "is_catchall": True},
        ])
        self.assertEqual(custom_tiers[0]["tickers"], ["SOFI", "PLTR"])
        self.assertEqual(cfg_mod.classify_ticker_to_tier("PLTR", custom_tiers)["id"], "tier1")
        with patch.object(tl_mod, "get_content_tiers", return_value=custom_tiers):
            strat = tl_mod.classify_ticker_strategy("PLTR")
            self.assertEqual(strat["strategy_code"], "solo_ticker")
            self.assertEqual(strat["tier"], "Tier 1 · Core")

        # Planner dashboard exposes content_tiers & exact monthly_target = weekly_target * 4
        with patch.object(plan_mod, "get_content_tiers", return_value=custom_tiers):
            dash = plan_mod.compute_channel_dashboard()
            self.assertEqual(len(dash["quotas"]), 2)
            self.assertEqual(dash["quotas"][0]["weekly_target"], 4)
            self.assertEqual(dash["quotas"][0]["monthly_target"], 16)
            self.assertEqual(dash["quotas"][1]["weekly_target"], 2)
            self.assertEqual(dash["quotas"][1]["monthly_target"], 8)

        # GET / PUT /api/config round-trip (isolated temp config so live ~/.clipcutter/config.json is never mutated)
        with tempfile.TemporaryDirectory() as td:
            tmp_cfg = Path(td) / "config.json"
            with patch.object(cfg_mod, "CONFIG_PATH", tmp_cfg):
                client = cc.app.test_client()
                r_get = client.get("/api/config")
                self.assertEqual(r_get.status_code, 200)
                body = r_get.get_json()
                self.assertEqual(len(body["content_tiers"]), 4)
                self.assertEqual(len(body["default_content_tiers"]), 4)

                r_put = client.put("/api/config", json={"content_tiers": custom_tiers})
                self.assertEqual(r_put.status_code, 200)
                saved = r_put.get_json()["config"]["content_tiers"]
                self.assertEqual(len(saved), 2)
                self.assertEqual(saved[0]["tickers"], ["SOFI", "PLTR"])

    def test_optional_fiscal_chart_and_exec_quote_wrappers(self):
        """Verify optional Fiscal.ai chart & exec quote opportunity detection, attach-media/save-quote APIs, overlap replacement, and persistence."""
        import base64
        import os
        import shutil
        import uuid
        import cc_motion as mot_mod
        import clipcutter as cc

        units = [
            {"uid": 0, "start": 0.0, "end": 10.0, "keep": True, "text": "Today we are breaking down Nebius NBIS stock."},
            {"uid": 1, "start": 20.0, "end": 28.0, "keep": True, "text": "Nebius stock is in a massive 45% drawdown while EV/Sales compressed to 6x."},
            {"uid": 2, "start": 60.0, "end": 69.0, "keep": True, "text": "On the earnings call the CEO told investors GPU capacity is completely sold out."},
            {"uid": 3, "start": 105.0, "end": 114.0, "keep": True, "text": "Quarterly revenue growth accelerated 140% with expanding gross margin."},
        ]

        # 1. normalize_and_enrich_cues preserves optional slots as OFF / awaiting_asset without knocking out active cues
        raw = [
            {"template": "stat_hero", "label": "45% Drawdown", "start_sec": 20.5, "end_sec": 27.0, "props": {"statNumber": 45, "suffix": "%"}},
            {"template": "media_showcase", "optional_slot": "fiscal_chart", "label": "NBIS Drawdown Chart", "start_sec": 20.0, "end_sec": 27.0, "suggestion": "Drop dark Fiscal.ai drawdown chart", "props": {"ticker": "NBIS", "headline": "NBIS Drawdown"}},
            {"template": "exec_quote_card", "optional_slot": "exec_quote", "label": "CEO Call Quote", "start_sec": 60.0, "end_sec": 67.5, "suggestion": "Paste CEO quote", "props": {"speaker": "Arkady Volozh", "ticker": "NBIS"}},
        ]
        norm = mot_mod.normalize_and_enrich_cues(raw, units, max_duration=140.0)
        active = [c for c in norm if c.get("status") != "awaiting_asset"]
        opts = [c for c in norm if c.get("status") == "awaiting_asset"]
        self.assertEqual(len(active), 1)
        self.assertEqual(len(opts), 2)
        self.assertTrue(all(c["enabled"] is False for c in opts))

        # 2. Deterministic scanner detects both Fiscal.ai chart & Exec Quote opportunities
        det = mot_mod.suggest_optional_wrapper_slots(units, existing_cues=[], video_filename="771 - nbis review.mp4")
        kinds = {c["optional_slot"] for c in det}
        self.assertIn("fiscal_chart", kinds)
        self.assertIn("exec_quote", kinds)

        # 3. End-to-end Flask API test on a temporary roughcut job
        cc.init_db()
        jid = f"qa_wrap_{uuid.uuid4().hex[:8]}"
        job_dir = cc.ROUGHCUT_CACHE_DIR / jid
        with cc.with_db() as conn:
            conn.execute(
                "INSERT INTO roughcut_jobs (id, video_path, video_filename, status, video_info_json, analysis_json, motion_json) VALUES (?, ?, ?, 'ready', ?, ?, ?)",
                (
                    jid,
                    "/tmp/nbis.mp4",
                    "771 - nbis review.mp4",
                    json.dumps({"duration": 140.0}),
                    json.dumps({"units": units}),
                    json.dumps({"cues": active, "density": "high", "music_mode": "off"}),
                ),
            )
            conn.commit()
        client = cc.app.test_client()
        try:
            # Suggest opportunities ($0)
            rs = client.post(f"/api/roughcut/jobs/{jid}/motion/suggest-opportunities", json={})
            self.assertEqual(rs.status_code, 200)
            d_s = rs.get_json()
            self.assertGreaterEqual(d_s["added"], 2)
            cues_now = d_s["motion"]["cues"]
            chart_slot = next(c for c in cues_now if c.get("optional_slot") == "fiscal_chart")
            quote_slot = next(c for c in cues_now if c.get("optional_slot") == "exec_quote")

            # toggle_all must NEVER auto-enable awaiting_asset slots
            rt = client.put(f"/api/roughcut/jobs/{jid}/motion", json={"action": "toggle_all", "enabled": True})
            self.assertEqual(rt.status_code, 200)
            for c in rt.get_json()["motion"]["cues"]:
                if c.get("status") == "awaiting_asset":
                    self.assertFalse(c["enabled"])

            # Attach dark Fiscal.ai PNG via clipboard base64 onto the overlapping chart slot
            tiny_png = base64.b64encode(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x60\x60\x60\x00\x00\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
            ).decode("ascii")
            ra = client.post(
                f"/api/roughcut/jobs/{jid}/motion/attach-media",
                json={"cue_id": chart_slot["id"], "image_b64": f"data:image/png;base64,{tiny_png}", "headline": "NBIS 45% Drawdown vs Sales"},
            )
            self.assertEqual(ra.status_code, 200, ra.get_data(as_text=True))
            da = ra.get_json()
            self.assertTrue(da["cue"]["enabled"])
            self.assertTrue(da["cue"]["user_custom"])
            self.assertEqual(da["cue"]["status"], "planned")
            self.assertTrue(os.path.isfile(da["cue"]["props"]["imagePath"]))
            # Overlapping active AI cue at 20.5-27.0s should be cleanly disabled
            self.assertGreaterEqual(da["replaced_count"], 1)

            # Save Exec Quote Card on the optional quote slot
            rq = client.post(
                f"/api/roughcut/jobs/{jid}/motion/save-quote",
                json={
                    "cue_id": quote_slot["id"],
                    "speaker": "Arkady Volozh",
                    "role": "CEO, Nebius Group",
                    "source": "Q3 Earnings Call",
                    "ticker": "NBIS",
                    "quote": "Every megawatt of our 2026 GPU capacity is already contracted.",
                    "highlightPhrase": "already contracted",
                },
            )
            self.assertEqual(rq.status_code, 200, rq.get_data(as_text=True))
            dq = rq.get_json()
            self.assertTrue(dq["cue"]["enabled"])
            self.assertEqual(dq["cue"]["template"], "exec_quote_card")
            self.assertEqual(dq["cue"]["props"]["speaker"], "Arkady Volozh")

            # Verify weave_cues_with_framed_phase3 preserves user-attached custom wrappers on AI regenerate
            woven = mot_mod.weave_cues_with_framed_phase3([], [], previous_cues=dq["motion"]["cues"])
            woven_ids = {c["id"] for c in woven}
            self.assertIn(chart_slot["id"], woven_ids)
            self.assertIn(quote_slot["id"], woven_ids)
        finally:
            with cc.with_db() as conn:
                conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
                conn.commit()
            shutil.rmtree(job_dir, ignore_errors=True)

    def test_motion_studio_tokens_registry_and_api(self):
        """Verify Motion Studio design tokens, presets, template governance rules, cache invalidation, and /api/motion/studio."""
        from unittest.mock import patch
        import cc_config as cfg_mod
        import clipcutter as cc

        # 1. Registry completeness: all 36 templates have sample_props, category, label, trigger copy
        self.assertEqual(len(mot.TEMPLATE_REGISTRY), 39)
        self.assertIn("geo_map_story", mot.TEMPLATE_BY_ID)
        for entry in mot.TEMPLATE_REGISTRY:
            self.assertIn(entry["id"], mot.VALID_TEMPLATES)
            self.assertTrue(entry.get("label"))
            self.assertTrue(entry.get("when_ai_uses"))
            self.assertIsInstance(entry.get("sample_props"), dict)

        # 2. Style hash backwards compatibility for default Royal Navy & Gold + invalidation on Vox Editorial
        cue = {"id": "m_geo1", "template": "geo_map_story", "duration_sec": 7.5, "transparent": False, "props": {"ticker": "NBIS"}}
        base_hash = mot._cue_hash(cue)
        default_style_hash = mot._cue_hash(cue, motion_style=cfg_mod.get_default_motion_style())
        self.assertEqual(base_hash, default_style_hash, "Default Royal Navy & Gold style must preserve existing cache hash")

        vox_style = cfg_mod.resolve_motion_style({}, "vox_editorial")
        self.assertEqual(vox_style["surface_mode"], "editorial_paper")
        self.assertEqual(vox_style["font_pairing"], "editorial_serif")
        vox_hash = mot._cue_hash(cue, motion_style=vox_style)
        self.assertNotEqual(base_hash, vox_hash, "Switching to Vox Editorial must invalidate stale render cache hash")

        # 3. Template governance rules filter AI Director prompt & enforce disabled templates / custom caps
        units = [{"start": 0.0, "end": 180.0, "keep": True, "text": "Nebius is building AI data centers in Finland and the US."}]
        rules = {
            "time_rewind": {"enabled": False, "max_per_video": None},
            "geo_map_story": {"enabled": True, "max_per_video": 1},
        }
        prompt = mot.build_director_prompt(units, density="high", template_rules=rules)
        self.assertNotIn('"time_rewind"', prompt)
        self.assertIn('"geo_map_story"', prompt)

        raw = [
            {"template": "time_rewind", "start_sec": 5.0, "end_sec": 11.0, "props": {"ticker": "NBIS"}},
            {"template": "geo_map_story", "start_sec": 20.0, "end_sec": 28.0, "props": {"ticker": "NBIS", "title": "Map 1"}},
            {"template": "geo_map_story", "start_sec": 50.0, "end_sec": 58.0, "props": {"ticker": "NBIS", "title": "Map 2 Capped"}},
        ]
        cleaned = mot.normalize_and_enrich_cues(raw, units, max_duration=180.0, template_rules=rules)
        tpls = [c["template"] for c in cleaned]
        self.assertNotIn("time_rewind", tpls)
        self.assertEqual(tpls.count("geo_map_story"), 1)

        # 4. /api/motion/studio GET + PUT + reset round-trip (isolated temp config.json)
        with tempfile.TemporaryDirectory() as td:
            tmp_cfg = Path(td) / "config.json"
            with patch.object(cfg_mod, "CONFIG_PATH", tmp_cfg):
                client = cc.app.test_client()
                # Exercise the same local origin as the desktop window, independent
                # of whether an earlier test happened to set app.testing.
                origin = "http://127.0.0.1:5557"
                request_args = {"base_url": origin, "headers": {"Origin": origin}}
                rg = client.get("/api/motion/studio", **request_args)
                self.assertEqual(rg.status_code, 200)
                dg = rg.get_json()
                self.assertTrue(dg["ok"])
                self.assertEqual(len(dg["templates"]), 39)
                self.assertGreaterEqual(len(dg["presets"]), 4)
                self.assertEqual(dg["style"]["preset_id"], "royal_navy_gold")

                rp = client.put(
                    "/api/motion/studio",
                    **request_args,
                    json={
                        "style": vox_style,
                        "template_rules": rules,
                        "custom_presets": [{"id": "macro_deck", "name": "Macro Deck", "style": vox_style}],
                    },
                )
                self.assertEqual(rp.status_code, 200)
                dp = rp.get_json()
                self.assertEqual(dp["style"]["surface_mode"], "editorial_paper")
                self.assertFalse(next(t for t in dp["templates"] if t["id"] == "time_rewind")["enabled"])
                self.assertEqual(next(t for t in dp["templates"] if t["id"] == "geo_map_story")["max_per_video"], 1)
                self.assertTrue(any(p["id"] == "macro_deck" for p in dp["presets"]))

                # Reset restores Royal Navy & Gold cleanly
                rr = client.put("/api/motion/studio", json={"reset_defaults": True}, **request_args)
                self.assertEqual(rr.status_code, 200)
                self.assertEqual(rr.get_json()["style"]["preset_id"], "royal_navy_gold")

    def test_kalshi_ad_card_toggle_persistence(self):
        """Verify Studio cards default kalshi_ad=False and toggle cleanly via PUT /api/pipeline/projects/<id>."""
        import clipcutter as cc

        client = cc.app.test_client()
        rc = client.post("/api/pipeline/cards", json={"ticker": "SOFI", "title": "SoFi Kalshi Ad Test", "stage": "idea"})
        self.assertEqual(rc.status_code, 200, rc.get_data(as_text=True))
        proj = rc.get_json()["project"]
        pid = proj["id"]
        try:
            self.assertFalse(proj["kalshi_ad"])

            # Toggle Kalshi Ad ON
            r_on = client.put(f"/api/pipeline/projects/{pid}", json={"kalshi_ad": True})
            self.assertEqual(r_on.status_code, 200)
            self.assertTrue(r_on.get_json()["project"]["kalshi_ad"])

            # Verify persisted on fresh GET
            r_get = client.get(f"/api/producer/projects/{pid}")
            self.assertEqual(r_get.status_code, 200)
            self.assertTrue(r_get.get_json()["project"]["kalshi_ad"])

            # Toggle Kalshi Ad OFF
            r_off = client.put(f"/api/pipeline/projects/{pid}", json={"kalshi_ad": False})
            self.assertEqual(r_off.status_code, 200)
            self.assertFalse(r_off.get_json()["project"]["kalshi_ad"])
        finally:
            client.delete(f"/api/producer/projects/{pid}")

    def test_sam2_cutout_engine_and_non_destructive_restore(self):
        """Verify SAM 2.1 local MPS cutout engine, /api/media/cutout/status, and non-destructive Brand Kit cutout + restore."""
        import io
        from PIL import Image
        import cc_cutout as cutout
        import clipcutter as cc

        st = cutout.get_cutout_status()
        self.assertTrue(st["available"], f"SAM 2 unavailable: {st}")

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        r_st = client.get("/api/media/cutout/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json()["available"])

        sample_hs = Path("/Users/Tevis_1/Claude Projects/NeonProject/brand_engine/assets/headshots/tevis_center_neutral.jpg")
        if not sample_hs.is_file():
            self.skipTest("Sample headshot not found on disk")

        # 1. Direct SAM 2.1 cutout produces valid transparent RGBA PNG preserving whole torso/blazer (IoU >= 0.85)
        raw_bytes = sample_hs.read_bytes()
        png_bytes, meta = cutout.cutout_image_bytes(raw_bytes, mode="portrait", trim=True)
        self.assertEqual(meta["engine"], "sam2.1-hiera-small")
        self.assertGreaterEqual(meta["iou"], 0.85)
        out_im = Image.open(io.BytesIO(png_bytes))
        self.assertEqual(out_im.mode, "RGBA")
        self.assertTrue(cutout.image_has_transparency(out_im))

        # 2. Non-destructive Brand Kit upload -> SAM 2 cutout -> Restore Original round-trip
        r_up = client.post(
            "/api/thumb-studio/assets",
            data={"kind": "headshot", "label": "SAM2 QA Pose", "file": (io.BytesIO(raw_bytes), "qa_pose.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_up.status_code, 200, r_up.get_data(as_text=True))
        aid = r_up.get_json()["asset"]["id"]
        self.assertFalse(r_up.get_json()["asset"]["has_transparency"])
        try:
            r_cut = client.post(f"/api/thumb-studio/assets/{aid}/cutout", json={"mode": "portrait"})
            self.assertEqual(r_cut.status_code, 200, r_cut.get_data(as_text=True))
            d_cut = r_cut.get_json()
            self.assertTrue(d_cut["asset"]["has_transparency"])
            self.assertTrue(d_cut["asset"]["has_original_backup"])
            self.assertEqual(d_cut["cutout_meta"]["engine"], "sam2.1-hiera-small")

            # Restore untouched original non-destructively
            r_res = client.post(f"/api/thumb-studio/assets/{aid}/restore", json={})
            self.assertEqual(r_res.status_code, 200, r_res.get_data(as_text=True))
            self.assertFalse(r_res.get_json()["asset"]["has_transparency"])
        finally:
            client.delete(f"/api/thumb-studio/assets/{aid}")

    def test_whisperx_wav2vec2_aligner_and_api_status(self):
        """Verify WhisperX wav2vec2 CTC aligner math, finance normalization, config toggle, and real audio alignment."""
        import numpy as np
        import cc_align as aligner
        import cc_roughcut as rc
        import clipcutter as cc

        # 1. Finance numeral / ticker normalization
        self.assertEqual(aligner._number_token_to_spoken("2027"), "TWENTY TWENTY SEVEN")
        self.assertEqual(aligner._number_token_to_spoken("$4.5B"), "FOUR POINT FIVE BILLION")
        self.assertEqual(aligner._number_token_to_spoken("42%"), "FORTY TWO PERCENT")
        self.assertEqual(aligner._number_token_to_spoken("Q4"), "Q FOUR")
        self.assertIn("AND", aligner._number_token_to_spoken("S&P"))

        # 2. Deterministic synthetic CTC trellis + Viterbi backtrack sanity
        T, V = 20, 10
        em = np.full((T, V), -10.0, dtype=np.float32)
        em[:, 0] = -0.05  # blank default
        em[4, 2] = -0.01
        em[8, 3] = -0.01
        em[12, 4] = -0.01
        tr = aligner._build_trellis(em, [2, 3, 4], blank_id=0)
        emits = aligner._backtrack_trellis(tr, em, [2, 3, 4], blank_id=0)
        self.assertIsNotNone(emits)
        self.assertEqual([e[1] for e in emits], [4, 8, 12])

        # 3. Flask status endpoint & non-destructive config toggle
        st = aligner.get_align_status()
        self.assertTrue(st["available"], f"wav2vec2 aligner unavailable: {st}")
        client = cc.app.test_client()
        r_st = client.get("/api/media/align/status")
        self.assertEqual(r_st.status_code, 200)
        d_st = r_st.get_json()
        self.assertTrue(d_st["ok"])
        self.assertTrue(d_st["available"])

        orig_cfg = cc.load_config()
        orig_val = orig_cfg.get("whisperx_word_align", True)
        try:
            r_off = client.put("/api/config", json={"whisperx_word_align": False})
            self.assertEqual(r_off.status_code, 200)
            self.assertFalse(client.get("/api/media/align/status").get_json()["enabled"])
            r_on = client.put("/api/config", json={"whisperx_word_align": True})
            self.assertEqual(r_on.status_code, 200)
            self.assertTrue(client.get("/api/media/align/status").get_json()["enabled"])
        finally:
            client.put("/api/config", json={"whisperx_word_align": bool(orig_val)})

        # 4. Real-audio alignment smoke test on 6s slice of SoFi recording if present
        wav_path = Path.home() / ".clipcutter" / "roughcut" / "87642a0a2e78" / "audio_16k.wav"
        if wav_path.is_file():
            audio_info = rc.load_audio_and_energy(str(wav_path))
            sr = audio_info["sr"]
            seg = audio_info["raw"][int(950.17 * sr):int(955.99 * sr)]
            sample_words = [
                {"word": w, "start": 950.52 + i * 0.25, "end": 950.72 + i * 0.25, "prob": 0.9, "chunk_id": 139}
                for i, w in enumerate(["Because", "SoFi", "Bank", "grew", "its", "assets", "from", "approximately", "$56", "billion"])
            ]
            aligned, stats = aligner.align_words_on_audio(seg, sample_words, offset_sec=950.17, sr=sr)
            self.assertEqual(len(aligned), len(sample_words))
            self.assertEqual([w["word"] for w in aligned], [w["word"] for w in sample_words])
            self.assertGreaterEqual(stats["aligned"], 8)
            for i in range(len(aligned)):
                self.assertGreater(aligned[i]["end"], aligned[i]["start"])
                if i > 0:
                    self.assertGreaterEqual(aligned[i]["start"], aligned[i - 1]["end"])

    def test_realesrgan_upscale_engine_alpha_and_non_destructive_restore(self):
        """Verify Real-ESRGAN MPS 2x/4x upscaling, RGBA alpha preservation, /api/media/upscale, and Brand Kit restore."""
        import io
        from PIL import Image
        import cc_upscale as upscaler
        import clipcutter as cc

        st = upscaler.get_upscale_status()
        self.assertTrue(st["available"], f"Real-ESRGAN unavailable: {st}")
        self.assertTrue(st["weights_ready"], f"Real-ESRGAN weights missing: {st}")

        client = cc.app.test_client()
        r_st = client.get("/api/media/upscale/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json()["available"])
        self.assertTrue(r_st.get_json()["weights_ready"])

        # 1. RGBA transparent sprite upscaled 2x preserves exact dimensions AND transparent alpha channel
        rgba = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        for y in range(16, 48):
            for x in range(16, 48):
                rgba.putpixel((x, y), (45, 212, 168, 255))
        buf = io.BytesIO()
        rgba.save(buf, format="PNG")
        out_bytes, meta = upscaler.upscale_image_bytes(buf.getvalue(), scale=2)
        self.assertEqual(meta["engine"], "RealESRGAN_x4plus")
        self.assertTrue(meta["preserved_alpha"])
        self.assertEqual(meta["output_size"], [128, 128])
        with Image.open(io.BytesIO(out_bytes)) as out_im:
            self.assertEqual(out_im.mode, "RGBA")
            self.assertEqual(out_im.size, (128, 128))
            self.assertEqual(out_im.getpixel((2, 2))[3], 0)
            self.assertGreater(out_im.getpixel((64, 64))[3], 230)

        # 2. Non-destructive Brand Kit upload -> Real-ESRGAN 2x upscale -> Restore Original round-trip
        r_up = client.post(
            "/api/thumb-studio/assets",
            data={"kind": "foreground", "label": "ESRGAN QA Prop", "file": (io.BytesIO(buf.getvalue()), "prop.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_up.status_code, 200, r_up.get_data(as_text=True))
        aid = r_up.get_json()["asset"]["id"]
        self.assertEqual(r_up.get_json()["asset"]["width"], 64)
        try:
            r_sr = client.post(f"/api/thumb-studio/assets/{aid}/upscale", json={"scale": 2})
            self.assertEqual(r_sr.status_code, 200, r_sr.get_data(as_text=True))
            d_sr = r_sr.get_json()
            self.assertEqual(d_sr["asset"]["width"], 128)
            self.assertTrue(d_sr["asset"]["has_original_backup"])
            self.assertTrue(d_sr["asset"]["has_transparency"])

            r_res = client.post(f"/api/thumb-studio/assets/{aid}/restore", json={})
            self.assertEqual(r_res.status_code, 200, r_res.get_data(as_text=True))
            self.assertEqual(r_res.get_json()["asset"]["width"], 64)
        finally:
            client.delete(f"/api/thumb-studio/assets/{aid}")

    def test_mediapipe_face_probe_and_916_reframe_api(self):
        """Verify MediaPipe FaceDetector status, smoothing/hold-keyframe math, face-safe probe, and 9:16 Short export."""
        import tempfile
        import cc_face as face_tracker
        import clipcutter as cc

        st = face_tracker.get_face_status()
        self.assertTrue(st["available"], f"MediaPipe unavailable: {st}")
        self.assertTrue(st["model_ready"], f"BlazeFace model missing: {st}")

        client = cc.app.test_client()
        r_st = client.get("/api/media/face/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json()["available"])

        # 1. Verify EMA deadzone & hold-keyframe preservation (no drift before sudden cut!)
        raw_pts = [(t * 0.5, 0.75) for t in range(10)] + [(5.0 + t * 0.5, 0.25) for t in range(6)]
        sm = face_tracker._smooth_crop_track(raw_pts)
        px = [(t, int(round(cx * 1280 - 202))) for t, cx in sm]
        kfs = face_tracker._compress_keyframes(px)
        self.assertGreaterEqual(len(kfs), 3)
        # Ensure pre-cut hold keyframe preserves steady x=758 up to t=4.5s before snapping to left speaker
        self.assertTrue(any(abs(t - 4.5) < 0.05 and x > 650 for t, x in kfs), f"Missing hold keyframe: {kfs}")
        expr = face_tracker._build_ffmpeg_crop_x_expr(kfs, max_x=876)
        self.assertIn("if(lt(t,", expr)

        # 2. Real livestream clip probe + 3-second 1080x1920 9:16 MP4 smoke test if present on disk
        sample_vid = Path("/Users/Tevis_1/ClipCutter_Clips/2026-09-14_Bootleg_Weekly_Sep_14/01_metr_raw.mp4")
        if sample_vid.is_file():
            r_pr = client.post("/api/media/face-probe", json={"video_path": str(sample_vid), "samples": 4})
            self.assertEqual(r_pr.status_code, 200, r_pr.get_data(as_text=True))
            pr = r_pr.get_json()
            self.assertTrue(pr["detected"])
            self.assertIn(pr["safe_overlay_side"], ("left", "right"))

            with tempfile.TemporaryDirectory() as td:
                out_mp4 = Path(td) / "test_916.mp4"
                res = face_tracker.reframe_video_to_916(sample_vid, out_mp4, sample_fps=2.0, max_duration_sec=3.0)
                self.assertTrue(res["ok"])
                self.assertEqual(res["output_size"], [1080, 1920])
                self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 100_000)

    def test_deepfilternet_studio_voice_polish_and_api(self):
        """Verify native DeepFilterNet3 binary status, WAV noise reduction, and lossless video remux."""
        import tempfile
        import wave
        import numpy as np
        import cc_audio_clean as audio_clean
        import clipcutter as cc

        st = audio_clean.get_audio_clean_status()
        self.assertTrue(st["available"], f"DeepFilterNet3 unavailable: {st}")
        self.assertIn("deep_filter", st["version"])

        client = cc.app.test_client()
        r_st = client.get("/api/media/clean-voice/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json()["available"])

        # 1. Synthetic noisy WAV (1s hiss + 1s voice-band harmonics + 1s hiss) -> verify real noise floor drop
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            in_wav = td_p / "noisy.wav"
            out_wav = td_p / "clean.wav"
            sr = 48000
            t = np.arange(sr * 3, dtype=np.float32) / sr
            rng = np.random.default_rng(7)
            sig = rng.normal(0.0, 0.03, len(t)).astype(np.float32)
            # Voice burst in middle second (220Hz + harmonics)
            mid = (t >= 1.0) & (t < 2.0)
            sig[mid] += 0.25 * np.sin(2 * np.pi * 220 * t[mid]) + 0.12 * np.sin(2 * np.pi * 440 * t[mid])
            pcm = np.clip(sig * 32767.0, -32768, 32767).astype(np.int16)
            with wave.open(str(in_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm.tobytes())

            res_w = audio_clean.clean_wav_file(in_wav, out_wav, atten_lim_db=35.0, post_filter=True)
            self.assertTrue(res_w["ok"])
            self.assertTrue(out_wav.is_file())
            self.assertGreater(res_w["noise_reduction_db"], 5.0)

            # 2. Lossless video remux smoke test on real livestream clip if present
            sample_vid = Path("/Users/Tevis_1/ClipCutter_Clips/2026-09-14_Bootleg_Weekly_Sep_14/01_metr_raw.mp4")
            if sample_vid.is_file():
                out_mp4 = td_p / "clean_clip.mp4"
                res_v = audio_clean.polish_video_audio(sample_vid, out_mp4, max_duration_sec=4.0)
                self.assertTrue(res_v["ok"])
                self.assertTrue(res_v["video_lossless_copy"])
                self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 100_000)

    def test_chatterbox_voice_patch_sidecar_status_and_routes(self):
        """Verify isolated Chatterbox sidecar venv status, clean 10s voice-ref extractor, and Rough Cut voice-patch routes."""
        import tempfile
        import cc_voice_patch as voice_patch
        import clipcutter as cc

        st = voice_patch.get_voice_patch_status()
        self.assertTrue(st["available"], f"Chatterbox sidecar unavailable: {st}")
        self.assertIn("chatterbox_venv", st["sidecar_python"])

        self.enterContext(mock.patch.dict(cc.app.config, TESTING=True))
        client = cc.app.test_client()
        r_st = client.get("/api/media/voice-patch/status")
        self.assertEqual(r_st.status_code, 200)
        d_st = r_st.get_json()
        self.assertTrue(d_st["ok"])
        self.assertTrue(d_st["available"])

        # Verify automatic cleanest 10s speech-reference extraction on real SoFi audio if present
        sofi_wav = Path.home() / ".clipcutter" / "roughcut" / "87642a0a2e78" / "audio_16k.wav"
        if sofi_wav.is_file():
            with tempfile.TemporaryDirectory() as td:
                ref_out = Path(td) / "ref_10s.wav"
                info = voice_patch.extract_clean_voice_ref(sofi_wav, ref_out, ref_sec=10.0)
                self.assertTrue(ref_out.is_file() and ref_out.stat().st_size > 200_000)
                self.assertAlmostEqual(info["duration_sec"], 10.0, delta=0.5)
                self.assertGreater(info["target_speech_dbfs"], -40.0)

            r_list = client.get("/api/roughcut/jobs/87642a0a2e78/voice-patches")
            self.assertEqual(r_list.status_code, 200)
            self.assertTrue(r_list.get_json()["ok"])

    def test_motion_fact_check_auditor_and_stale_year_auto_heal(self):
        """Regression for Sunday NBIS Dec 2025 bug: verify prompt date grounding, stale-year auto-heal, and ungrounded-stat flags."""
        import copy
        import datetime
        import cc_motion as mot
        import cc_motion_registry as reg

        # 1. Registry prompt specs must not bias the LLM with stale 2025 dates
        cat = reg.build_prompt_template_catalog()
        self.assertNotIn("Sept 2025", cat)
        self.assertNotIn("SEP 2025", cat)
        self.assertNotIn("Q3 2025", cat)

        # 2. Director prompt must ground today's exact recording date & year
        sample_units = [
            {"start": 400.0, "end": 418.0, "keep": True, "text": "And on December 2nd, three days ago, residents filed a federal lawsuit against Microsoft, Nebius, and DataOne."},
            {"start": 455.0, "end": 472.0, "keep": True, "text": "Now on December 3rd, two days ago as of this recording, Rosenblatt reiterated its $304 price target. 150 megawatts is expected by the end of the year."},
            {"start": 920.0, "end": 935.0, "keep": True, "text": "I have this thesis of consolidation going into 2027, and many smaller neocloud providers will not succeed."},
        ]
        prompt = mot.build_director_prompt(sample_units, reference_date=datetime.date(2026, 12, 6))
        self.assertIn("December 06, 2026", prompt)
        self.assertIn("Current Year = **2026**", prompt)
        self.assertIn("ZERO FABRICATED NUMBERS RULE", prompt)

        # 3. Auditor catches Dec 2, 2025, Dec 3, 2025, Year-End 2025, and invented "200+ Operators"
        cues = [
            {
                "id": "m_lawsuit", "template": "news_callout", "enabled": True, "start_sec": 405.0, "end_sec": 415.0,
                "label": "Vineland Federal Lawsuit",
                "props": {"sourcePill": "Legal Notice · Dec 2, 2025", "headline": "Residents File Federal Lawsuit"},
            },
            {
                "id": "m_rosen", "template": "timeline_milestones", "enabled": True, "start_sec": 457.0, "end_sec": 469.0,
                "label": "Rosenblatt Target",
                "props": {"events": [
                    {"date": "Dec 3, 2025", "title": "$304 Price Target", "subtitle": "Reiterated buy rating"},
                    {"date": "Year-End 2025", "title": "150 MW Target", "subtitle": "Expected capacity"},
                ]},
            },
            {
                "id": "m_invented", "template": "lower_third_stat", "enabled": True, "start_sec": 924.0, "end_sec": 932.0,
                "label": "Neocloud Consolidation",
                "props": {"statValue": "200+", "detail": "Consolidation separating winners from 200+ operators into 2027"},
            },
        ]
        c_audit = copy.deepcopy(cues)
        s_audit = mot.audit_motion_cues_against_transcript(c_audit, sample_units, reference_date=datetime.date(2026, 12, 6), auto_heal_stale_years=False)
        self.assertEqual(s_audit["error_count"], 2)
        self.assertEqual(s_audit["warning_count"], 1)
        self.assertTrue(any(f["type"] == "stale_year" for f in c_audit[0]["audit_flags"]))
        self.assertTrue(any(f["type"] == "stale_year" for f in c_audit[1]["audit_flags"]))
        self.assertTrue(any(f["type"] == "ungrounded_number" and f["found"] == "200+" for f in c_audit[2]["audit_flags"]))

        # 4. Auto-heal automatically corrects blatant Dec 2, 2025 -> Dec 2, 2026 & Year-End 2025 -> Year-End 2026
        c_heal = copy.deepcopy(cues)
        s_heal = mot.audit_motion_cues_against_transcript(c_heal, sample_units, reference_date=datetime.date(2026, 12, 6), auto_heal_stale_years=True)
        self.assertEqual(s_heal["error_count"], 0)
        self.assertEqual(s_heal["auto_healed_count"], 2)
        self.assertIn("Dec 2, 2026", c_heal[0]["props"]["sourcePill"])
        self.assertEqual(c_heal[1]["props"]["events"][0]["date"], "Dec 3, 2026")
        self.assertEqual(c_heal[1]["props"]["events"][1]["date"], "Year-End 2026")

    def test_part2_audit_waves_1_2_3_registry_variants_and_integrity(self):
        """Verify Part 2 Audit Waves 1-3: F07 category fix, G01-G07 guards, R01-R05 + A03 + 23 motion-25 variants & svgPrimitives."""
        import cc_motion_registry as reg

        catalog = reg.get_template_catalog()
        self.assertEqual(len(catalog), 39)
        # F07: text_behind_head_hook must use canonical 'overlay' category so category counts sum cleanly
        tbh = next(t for t in catalog if t["id"] == "text_behind_head_hook")
        self.assertEqual(tbh["category"], "overlay")
        valid_cats = {"core", "editorial", "pro", "overlay"}
        self.assertEqual(sum(1 for t in catalog if t["category"] in valid_cats), 39)

        # All 21 upgraded landscape templates default to the new design ("") with "classic" fallback (plus "indexed" on price_vs_fundamentals)
        by_id = {t["id"]: t for t in catalog}
        for tid in (
            "time_rewind", "news_callout", "drawdown_overlay", "price_vs_fundamentals", "ecosystem_flywheel",
            "stock_price_trace", "timeline_milestones", "verdict_gauge", "catalyst_chart", "stat_hero",
            "agenda_roadmap", "metric_compare", "bull_bear_matrix", "valuation_ladder", "scenario_projector",
            "exec_quote_card", "checklist_overlay", "ticker_bug_overlay", "pip_chart_frame", "pip_versus_frame",
            "geo_map_story",
        ):
            vids = [v["id"] for v in (by_id[tid].get("variants") or [])]
            self.assertIn("", vids, f"Missing default variant on {tid}")
            self.assertIn("classic", vids, f"Missing classic fallback on {tid}")
        self.assertIn("indexed", [v["id"] for v in by_id["price_vs_fundamentals"]["variants"]])

        # Shared svgPrimitives + all 28 new/revised components carry viewBox and hold final frame cleanly (no exit dissolve)
        src = Path(__file__).resolve().parent.parent / "motion_engine" / "src"
        self.assertTrue((src / "svgPrimitives.tsx").is_file())
        self.assertTrue((src / "priceInput.tsx").is_file())
        for fname in (
            "RewindDial.tsx", "MarkedEdition.tsx", "PairedChange.tsx", "ReturnLoop.tsx", "MoveBadge.tsx",
            "IndexedComparison.tsx", "ObservedTrace.tsx", "EventPins.tsx", "ActiveCheck.tsx",
            "PeriodBug.tsx", "DatedPip.tsx", "ExactCounter.tsx",
        ):
            txt = (src / fname).read_text(encoding="utf-8")
            self.assertIn("viewBox", txt, f"{fname} missing viewBox")
        # ExactCounter portrait center fixed from 529/531 -> 540
        ec_txt = (src / "ExactCounter.tsx").read_text(encoding="utf-8")
        self.assertIn("translate(540 494)", ec_txt)
        # F23 MeasuredType rejected (superseded by G05 directly in ShortTextBehindHeadTemplate)
        self.assertFalse((src / "MeasuredType.tsx").exists())

    def test_no_top_yellow_strip_no_exit_fade_and_v1_cut_snapping(self):
        """Verify: (1) top yellow strips removed from all slides, (2) no exit dissolve so dragged tails hold crisp, (3) V1 cut-boundary snapping within 2.0s."""
        import cc_roughcut as rc

        src = Path(__file__).resolve().parent.parent / "motion_engine" / "src"
        # 1. Zero top yellow/gold strips across svgPrimitives, PairedChange, short_templates, theme
        svg_prim = (src / "svgPrimitives.tsx").read_text(encoding="utf-8")
        self.assertNotIn("M0 0H", svg_prim, "Top gold strip must be removed from svgPrimitives backdrop")
        paired = (src / "PairedChange.tsx").read_text(encoding="utf-8")
        self.assertNotIn("M0 0H1920V14H0Z", paired, "Top gold strip must be removed from PairedChange")
        shorts_tsx = (src / "short_templates.tsx").read_text(encoding="utf-8")
        self.assertNotIn("Top brushed gold highlight bar", shorts_tsx)
        theme_tsx = (src / "theme.tsx").read_text(encoding="utf-8")
        self.assertNotIn('<rect x="56" y="30" width="90" height="5" fill={theme.gold} />', theme_tsx)

        # 2. Hold final frame at full opacity (no exit dissolve/slide-out) so dragged tails in Resolve stay crisp
        self.assertIn("return 1;", svg_prim)
        self.assertNotIn("interpolate(frame, [start, durationInFrames], [1, 0]", svg_prim)
        for fname in ("PairedChange.tsx", "RewindDial.tsx", "MarkedEdition.tsx", "ReturnLoop.tsx", "IndexedComparison.tsx", "templates_pro.tsx"):
            txt = (src / fname).read_text(encoding="utf-8")
            self.assertIn("const exitOp = 1;", txt, f"{fname} must hold final frame at exitOp = 1")
            self.assertNotIn("durationInFrames - 12), durationInFrames], [1, 0]", txt)
            self.assertNotIn("durationInFrames - 10), durationInFrames], [1, 0]", txt)
        mb_txt = (src / "MoveBadge.tsx").read_text(encoding="utf-8")
        self.assertIn("const exitProgress = 0;", mb_txt)

        # 3. Resolve FCPXML V1 Cut-Boundary Snapping within 2.0s (Start & End)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_vid = td_p / "src.mp4"
            g_start = td_p / "g_start.mov"
            g_end_ext = td_p / "g_end_ext.mov"
            g_end_trim = td_p / "g_end_trim.mov"
            g_intro = td_p / "g_intro.mov"
            for p in (src_vid, g_start, g_end_ext, g_end_trim, g_intro):
                p.write_bytes(b"fake")

            vinfo = {
                "fps": 30.0, "fps_num": 30, "fps_den": 1, "width": 1920, "height": 1080,
                "duration": 120.0, "has_audio": True, "audio_rate": 48000, "audio_channels": 2,
            }
            # 4 contiguous V1 clips:
            # Clip 0: tl 0..10s   (src 0..300)
            # Clip 1: tl 10..22s  (src 360..720)   <- V1 cut at tl=10s (300f)
            # Clip 2: tl 22..36s  (src 780..1200)  <- V1 cut at tl=22s (660f)
            # Clip 3: tl 36..52s  (src 1260..1740) <- V1 cut at tl=36s (1080f)
            tl = {
                "fps": 30.0, "fps_num": 30, "fps_den": 1, "total_frames": 1560,
                "kept_duration": 52.0, "raw_duration": 120.0, "cut_pct": 56.7, "clip_count": 4,
                "clips": [
                    {"index": 0, "start": 0.0, "end": 10.0, "raw_start": 0.0, "raw_end": 10.0,
                     "start_frame": 0, "end_frame": 300, "duration_frames": 300, "label": "C0"},
                    {"index": 1, "start": 12.0, "end": 24.0, "raw_start": 12.0, "raw_end": 24.0,
                     "start_frame": 360, "end_frame": 720, "duration_frames": 360, "label": "C1"},
                    {"index": 2, "start": 26.0, "end": 40.0, "raw_start": 26.0, "raw_end": 40.0,
                     "start_frame": 780, "end_frame": 1200, "duration_frames": 420, "label": "C2"},
                    {"index": 3, "start": 42.0, "end": 58.0, "raw_start": 42.0, "raw_end": 58.0,
                     "start_frame": 1260, "end_frame": 1740, "duration_frames": 480, "label": "C3"},
                ],
            }
            visuals = [
                # g_intro: starts at src 1.2s (tl 1.2s) -> must NOT snap back to 00:00!
                {
                    "id": "v0", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(g_intro), "filename": "g_intro.mov", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 1.2, "end_sec": 5.2, "duration_sec": 4.0,
                    "native_duration_sec": 14.0, "fps_num": 30, "fps_den": 1, "has_audio": False,
                },
                # g_start: starts at src 13.5s (tl 11.5s, 1.5s AFTER V1 cut at 10.0s!) -> should snap start to tl 10.0s!
                # Ends at tl 16.5s (far from 22s cut) -> dur becomes 6.5s.
                {
                    "id": "v1", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(g_start), "filename": "g_start.mov", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 13.5, "end_sec": 18.5, "duration_sec": 5.0,
                    "native_duration_sec": 15.0, "fps_num": 30, "fps_den": 1, "has_audio": False,
                },
                # g_end_ext: starts at src 19.0s (tl 17.0s, far from 10s cut), ends at tl 20.6s (1.4s BEFORE V1 cut at 22.0s)
                # -> should extend end forward onto the 22.0s cut (dur = 5.0s)!
                {
                    "id": "v2", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(g_end_ext), "filename": "g_end_ext.mov", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 19.0, "end_sec": 22.6, "duration_sec": 3.6,
                    "native_duration_sec": 13.6, "fps_num": 30, "fps_den": 1, "has_audio": False,
                },
                # g_end_trim: starts at src 34.0s (tl 30.0s), dur 7.0s -> raw end tl 37.0s (1.0s AFTER V1 cut at 36.0s)
                # -> should trim end back cleanly onto the 36.0s cut (dur = 6.0s >= 70% of 7.0s)!
                {
                    "id": "v3", "kind": "motion_graphic", "media_type": "video",
                    "file_path": str(g_end_trim), "filename": "g_end_trim.mov", "width": 1920, "height": 1080,
                    "enabled": True, "start_sec": 34.0, "end_sec": 41.0, "duration_sec": 7.0,
                    "native_duration_sec": 17.0, "fps_num": 30, "fps_den": 1, "has_audio": False,
                },
            ]
            out_xml = td_p / "cut_snap.fcpxml"
            rc.export_fcpxml(str(src_vid), vinfo, tl, str(out_xml), mode="prevet_multitrack", units=[], visuals=visuals, prevet_data={})

            root = ET.parse(out_xml).getroot()
            by_name = {}
            for parent_clip in root.findall(".//spine/asset-clip"):
                p_tl = _fcpx_dur_sec(parent_clip.attrib["offset"])
                p_src = _fcpx_dur_sec(parent_clip.attrib["start"])
                for child in parent_clip.findall("asset-clip"):
                    if child.attrib.get("lane") == "1" and child.attrib.get("ref") != "r2":
                        c_off = _fcpx_dur_sec(child.attrib["offset"])
                        c_dur = _fcpx_dur_sec(child.attrib["duration"])
                        tl_s = p_tl + (c_off - p_src)
                        by_name[child.attrib["name"]] = (round(tl_s, 3), round(tl_s + c_dur, 3), round(c_dur, 3))

            # g_intro must stay at 1.2s (not snapped to 00:00)
            self.assertAlmostEqual(by_name["g_intro"][0], 1.2, places=2, msg=f"g_intro wrongly snapped to 0: {by_name}")
            # g_start must snap start from 11.5s -> 10.0s (exact V1 cut!) and preserve end at 16.5s
            self.assertAlmostEqual(by_name["g_start"][0], 10.0, places=2, msg=f"g_start did not snap onto 10s cut: {by_name}")
            self.assertAlmostEqual(by_name["g_start"][1], 16.5, places=2, msg=f"g_start end drifted: {by_name}")
            # g_end_ext must extend end from 20.6s -> 22.0s (exact V1 cut!)
            self.assertAlmostEqual(by_name["g_end_ext"][0], 17.0, places=2, msg=f"g_end_ext start drifted: {by_name}")
            self.assertAlmostEqual(by_name["g_end_ext"][1], 22.0, places=2, msg=f"g_end_ext did not snap end to 22s cut: {by_name}")
            # g_end_trim must trim end from 37.0s -> 36.0s (exact V1 cut!)
            self.assertAlmostEqual(by_name["g_end_trim"][0], 30.0, places=2, msg=f"g_end_trim start drifted: {by_name}")
            self.assertAlmostEqual(by_name["g_end_trim"][1], 36.0, places=2, msg=f"g_end_trim did not snap end to 36s cut: {by_name}")

    def test_unrendered_motion_gate_and_override_modal(self):
        """Verify Step 3 -> Step 4 and Resolve exports block with an explicit override modal when enabled motion cues are unrendered."""
        html = (Path(__file__).resolve().parent.parent / "index.html").read_text(encoding="utf-8")
        # Modal markup + core helper & handlers
        for token in (
            'id="unrenderedMotionModal"',
            'id="unrenderedMotionRenderBtn"',
            'id="unrenderedMotionOverrideBtn"',
            "function _rcGetUnrenderedMotionInfo(job)",
            "function _rcOpenUnrenderedMotionModal(context, onOverride)",
            "function rcConfirmUnrenderedMotionOverride()",
            "function rcTriggerMotionRenderFromModal()",
            'id="pvMotionFooterRenderBtn"',
            'id="pvMotionContinueBtn"',
        ):
            self.assertIn(token, html, f"Missing expected unrendered-motion gate token: {token}")

        # Verify all 3 bypass paths (pvGoStep(4), pvExportPrevet, rcExportResolve) check needsRender & support bypassMotionGate
        self.assertIn("_rcOpenUnrenderedMotionModal('step4', () => pvGoStep(4, { bypassMotionGate: true }))", html)
        self.assertIn("_rcOpenUnrenderedMotionModal('export_prevet', () => pvExportPrevet({ bypassMotionGate: true }))", html)
        self.assertIn("_rcOpenUnrenderedMotionModal('export_studio', () => rcExportResolve({ bypassMotionGate: true }))", html)
        # Ensure awaiting_asset placeholder slots are excluded from unrendered cue counts
        self.assertIn("c.status !== 'awaiting_asset'", html)

    def test_title_lab_manual_winner_and_scoreboard_tracking(self):
        """Verify Manual titles can be logged as winners (with or without a prior LLM race) and tracked on the leaderboard."""
        import clipcutter as cc

        cc.init_db()
        cc.app.config["TESTING"] = True
        client = cc.app.test_client()
        created_race_ids = []
        created_pid = ""
        try:
            st0 = client.get("/api/title-lab/status").get_json()
            self.assertIn("manual", st0["leaderboard"]["counts"])
            base_manual = int(st0["leaderboard"]["counts"]["manual"])

            c_res = client.post("/api/pipeline/cards", json={"ticker": "MANQA", "title": "Manual QA Card", "stage": "packaging"})
            self.assertEqual(c_res.status_code, 200)
            created_pid = c_res.get_json()["project"]["id"]

            # 1. Direct manual title pick WITHOUT running an LLM race first
            r1 = client.post(
                "/api/title-lab/pick-winner",
                json={
                    "race_id": "",
                    "contender": "manual",
                    "title": "Why Wall Street MISSED This $10B Shift",
                    "thumbnail_hook": "$10B SHIFT",
                    "mechanism": "Manual Title (Tevis)",
                    "project_id": created_pid,
                    "ticker": "MANQA",
                    "topic": "Manual QA test",
                    "copy": False,
                },
            )
            self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
            d1 = r1.get_json()
            self.assertTrue(d1["ok"])
            self.assertTrue(d1["race_id"], "Direct manual pick must create a persisted title_races row")
            created_race_ids.append(d1["race_id"])
            self.assertEqual(d1["winner_contender"], "manual")
            self.assertEqual(d1["leaderboard"]["counts"]["manual"], base_manual + 1)
            self.assertEqual(d1["project"]["packaging"]["selected_title"], "Why Wall Street MISSED This $10B Shift")
            self.assertEqual(d1["project"]["packaging"]["title_brief"]["source"], "title_lab:manual")

            # 2. Loading source for the project restores the manual winner even with zero LLM contenders
            ls = client.post("/api/title-lab/load-source", json={"project_id": created_pid}).get_json()
            self.assertIsNotNone(ls.get("latest_race"))
            self.assertEqual(ls["latest_race"]["winner_contender"], "manual")
            self.assertEqual(ls["latest_race"]["winner_title"], "Why Wall Street MISSED This $10B Shift")
            self.assertEqual(ls["latest_race"]["winner_hook"], "$10B SHIFT")
        finally:
            if created_race_ids:
                with cc.with_db() as conn:
                    for rid in created_race_ids:
                        conn.execute("DELETE FROM title_races WHERE id = ?", (rid,))
                    conn.commit()
            if created_pid:
                client.delete(f"/api/producer/projects/{created_pid}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
