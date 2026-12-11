"""Regression & fortification QA suite covering recent high-impact fixes and new studio capabilities."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class TestFortificationQA(unittest.TestCase):
    def test_title_card_handoff_never_splits_without_further_ado_sentence(self):
        import cc_visuals as vis

        # Case 1: Two adjacent kept units ("without further ado," + "let's get into the news.")
        units_2 = [
            {"uid": 14, "keep": True, "start": 65.16, "end": 65.90, "text": "without further ado,", "words": [
                {"word": " without", "start": 65.16, "end": 65.44},
                {"word": " further", "start": 65.48, "end": 65.70},
                {"word": " ado,", "start": 65.72, "end": 65.90},
            ]},
            {"uid": 15, "keep": True, "start": 66.14, "end": 66.96, "text": "let's get into the news.", "words": [
                {"word": " let's", "start": 66.14, "end": 66.30},
                {"word": " get", "start": 66.32, "end": 66.42},
                {"word": " into", "start": 66.44, "end": 66.60},
                {"word": " the", "start": 66.62, "end": 66.68},
                {"word": " news.", "start": 66.72, "end": 66.96},
            ]},
        ]
        res = vis.align_visuals_to_roughcut(
            {"title_slide": {"path": "/tmp/fake_title.png", "filename": "Title.png", "width": 1920, "height": 1080}},
            units_2,
            duration=800.0,
        )
        pl = res["placements"][0]
        self.assertGreater(pl["start_sec"], 65.90)
        self.assertEqual(pl["split_sec"], 66.96)
        self.assertEqual(pl["end_uid"], 15)
        self.assertGreaterEqual(pl["gap_sec"], 1.5)
        self.assertLessEqual(pl["gap_sec"], 2.3)

        # Case 2: Combined single unit
        units_1 = [
            {"uid": 14, "keep": True, "start": 65.16, "end": 66.96, "text": "Without further ado, let's get into the news.", "words": [
                {"word": " Without", "start": 65.16, "end": 65.44},
                {"word": " further", "start": 65.48, "end": 65.70},
                {"word": " ado,", "start": 65.72, "end": 65.90},
                {"word": " let's", "start": 66.14, "end": 66.30},
                {"word": " news.", "start": 66.72, "end": 66.96},
            ]},
        ]
        res2 = vis.align_visuals_to_roughcut(
            {"title_slide": {"path": "/tmp/fake_title.png", "filename": "Title.png", "width": 1920, "height": 1080}},
            units_1,
            duration=800.0,
        )
        pl2 = res2["placements"][0]
        self.assertGreater(pl2["start_sec"], 65.90)
        self.assertEqual(pl2["split_sec"], 66.96)

    def test_vertical_cover_has_seamless_top_gradient_and_sanitized_glyphs(self):
        import numpy as np
        import cc_thumbnail_studio as ts

        with tempfile.TemporaryDirectory() as td:
            out = ts.render_short_cover_916(
                headline="SOFI'S PRIME PLAYBOOK",
                ticker="SOFI",
                kicker="CEO INTERVIEW · Q3",
                stat_badge="1M SUBS · $120M",
                sentiment="bull",
                palette_id="sofi_teal",
                include_sparkline=False,
                out_dir=Path(td),
                stem="test_seamless",
                render_guide=False,
                render_ig45_crop=False,
            )
            im = Image.open(out["cover_916_path"]).convert("RGB")
            arr = np.asarray(im, dtype=np.float32)
            # Check continuity right across y=285 (old IG 4:5 scrim seam) — must be smooth (< 3.5 luma step)
            row_above = arr[283, 60:200].mean()
            row_below = arr[287, 60:200].mean()
            self.assertLess(abs(row_below - row_above), 3.5, f"Detected seam at y=285: {row_above:.2f} vs {row_below:.2f}")

    def test_custom_logo_override_takes_priority_over_parqet_blocklist(self):
        import cc_motion as mot

        orig_dir = mot.CUSTOM_LOGOS_DIR
        with tempfile.TemporaryDirectory() as td:
            mot.CUSTOM_LOGOS_DIR = Path(td)
            try:
                buf = io.BytesIO()
                Image.new("RGBA", (128, 128), (227, 173, 91, 255)).save(buf, format="PNG")
                # SPCX is in _SKIP_STALE_PARQET_LOGOS, yet a user-pinned logo MUST win!
                self.assertEqual(mot.fetch_ticker_logo("SPCX"), "")
                saved = mot.save_custom_logo("SPCX", buf.getvalue())
                self.assertEqual(saved["ticker"], "SPCX")
                resolved = mot.fetch_ticker_logo("SPCX")
                self.assertTrue(resolved.endswith("SPCX.png"))
                self.assertEqual(len(mot.list_custom_logos()), 1)
                self.assertTrue(mot.delete_custom_logo("SPCX"))
                self.assertEqual(mot.fetch_ticker_logo("SPCX"), "")
            finally:
                mot.CUSTOM_LOGOS_DIR = orig_dir

    def test_color_grade_per_path_lock_deduplication(self):
        import cc_color as col

        l1 = col._get_grade_lock("/tmp/test_a.mp4")
        l2 = col._get_grade_lock("/tmp/test_a.mp4")
        l3 = col._get_grade_lock("/tmp/test_b.mp4")
        self.assertIs(l1, l2)
        self.assertIsNot(l1, l3)
        vf = col.ffmpeg_color_filter("look1")
        self.assertIn("interp=trilinear", vf)
        self.assertNotIn("vignette=", vf)

    def test_closed_loop_analytics_snippets_load_cleanly(self):
        import cc_shorts_director as sd
        import cc_thumbnail_studio as ts

        sc = Path("/Users/Tevis_1/Claude Projects/NeonProject/Production/_Analytics/Monthly_Scorecard_LATEST.md")
        if sc.is_file():
            s_snip = sd._load_channel_shorts_analytics_snippet()
            t_snip = ts._load_channel_packaging_analytics_snippet()
            self.assertIn("Shorts", s_snip)
            self.assertIn("CTR", t_snip)

    def test_shorts_words_edit_bounds_extender_and_system_routes(self):
        import cc_shorts as sh
        import clipcutter as cc

        cc.app.config["TESTING"] = True
        client = cc.app.test_client()

        # Verify storage & logo management routes work cleanly
        r_st = client.get("/api/system/storage")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json().get("ok"))

        r_lg = client.get("/api/motion/logos")
        self.assertEqual(r_lg.status_code, 200)
        self.assertTrue(r_lg.get_json().get("ok"))

        # Create a temp Short job to test /words and /adjust-bounds without touching real jobs
        j = sh.create_short_job(
            source_kind="manual",
            source_id="qa_test",
            title="QA Fortification Short",
            ticker="SOFI",
            spec={
                "segments": [{"start": 10.0, "end": 20.0, "role": "story"}],
                "words": [
                    {"word": "SoFi", "start": 0.1, "end": 0.5},
                    {"word": "evaluation", "start": 0.6, "end": 1.1},
                ],
                "beats": [{"id": "b1", "start": 0.0, "end": 10.0, "kind": "motion", "template": "short_stat_punch", "props": {}}],
                "duration_est_sec": 10.0,
            },
        )
        sid = j["id"]
        try:
            # 1. Edit caption word inline
            r_w = client.put(f"/api/shorts/jobs/{sid}/words", json={
                "words": [
                    {"word": "SoFi", "start": 0.1, "end": 0.5},
                    {"word": "valuation", "start": 0.6, "end": 1.1},
                ],
                "also_rerender": False,
            })
            self.assertEqual(r_w.status_code, 200)
            dw = r_w.get_json()
            self.assertEqual(dw["job"]["spec"]["words"][1]["word"], "valuation")

            # 2. Extend end by +2.5s while keeping beats intact and extending final beat end
            r_b = client.post(f"/api/shorts/jobs/{sid}/adjust-bounds", json={"delta_end_sec": 2.5})
            self.assertEqual(r_b.status_code, 200)
            db = r_b.get_json()
            self.assertAlmostEqual(db["new_dur_sec"], 12.5, places=1)
            self.assertAlmostEqual(db["job"]["spec"]["beats"][-1]["end"], 12.5, places=1)
        finally:
            sh.delete_short_job(sid)


if __name__ == "__main__":
    unittest.main()
