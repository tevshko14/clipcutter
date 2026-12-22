import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_db
import cc_short_video as sv
import cc_shorts as shorts_eng
import clipcutter as cc


class CreateShortWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self._db_path = Path(self._tmp.name) / "clipcutter.db"
        self._orig_db = cc_db.DB_PATH
        self._orig_cc_db = cc.DB_PATH
        cc_db.DB_PATH = self._db_path
        cc.DB_PATH = self._db_path
        cc_db.init_db()
        self.client = cc.app.test_client()
        self.base = "http://127.0.0.1:5557"
        self.headers = {"Origin": self.base}

    def tearDown(self):
        cc_db.DB_PATH = self._orig_db
        cc.DB_PATH = self._orig_cc_db
        self._tmp.cleanup()

    def test_normalize_manual_segments(self):
        segs = shorts_eng._normalize_manual_segments(
            [
                {"start": 40.0, "end": 70.0},
                {"start": 5.0, "end": 22.0},
                {"start": 21.98, "end": 30.0},  # merges with [5, 22]
                {"start": 80.0, "end": 80.1},   # sliver dropped
            ],
            total_dur=90.0,
        )
        self.assertEqual(len(segs), 2)
        self.assertEqual((segs[0]["start"], segs[0]["end"]), (5.0, 30.0))
        self.assertEqual((segs[1]["start"], segs[1]["end"]), (40.0, 70.0))

    def test_import_edited_with_manual_segments_and_caption_styles(self):
        fake_mp4 = Path(self._tmp.name) / "shorts-dec-mu-earnings.mp4"
        fake_mp4.write_bytes(b"0000")
        sample_words = [
            {"word": "Intro", "start": 1.0, "end": 1.4},
            {"word": "MU", "start": 11.0, "end": 11.5},
            {"word": "earnings", "start": 11.6, "end": 12.1},
            {"word": "middle", "start": 25.0, "end": 25.5},
            {"word": "surged", "start": 42.0, "end": 42.5},
        ]
        with patch.object(sv, "_probe_media", return_value={"width": 1920, "height": 1080, "duration": 60.0, "fps": 30.0}), \
             patch.object(sv, "align_short_transcript", return_value=(sample_words, "mock")):
            res = shorts_eng.import_edited_short_video(
                fake_mp4,
                title="MU Earnings",
                ticker="MU",
                layout="floating_card",
                allow_ai_cuts=False,
                auto_direct=False,
                auto_render=False,
                segments=[{"start": 10.0, "end": 20.0}, {"start": 40.0, "end": 50.0}],
                caption_style="marker_sweep",
                caption_font_size=64,
                caption_word_gap=30,
                caption_letter_spacing=0.035,
                max_words_per_line=2,
                caption_y=1340,
            )
        self.assertTrue(res["ok"])
        spec = res["job"]["spec"]
        self.assertEqual(spec["duration_est_sec"], 20.0)
        self.assertEqual(len(spec["segments"]), 2)
        self.assertEqual(spec["caption_style"], "marker_sweep")
        self.assertEqual(spec["caption_font_size"], 64)
        self.assertEqual(spec["caption_word_gap"], 30)
        self.assertEqual(spec["caption_letter_spacing"], 0.035)
        self.assertEqual(spec["max_words_per_line"], 2)
        self.assertEqual(spec["caption_y"], 1340)
        # Only words inside [10,20] and [40,50] remain, remapped into [0..20]
        kept_words = [w["word"] for w in spec["words"]]
        self.assertEqual(kept_words, ["MU", "earnings", "surged"])
        self.assertAlmostEqual(spec["words"][0]["start"], 1.0, places=2)
        self.assertAlmostEqual(spec["words"][2]["start"], 12.0, places=2)

    def test_probe_upload_and_preview_media_token_policy(self):
        fake_mp4 = Path(self._tmp.name) / "davinci_export.mp4"
        fake_mp4.write_bytes(b"fake-mp4-bytes")
        with patch.object(sv, "_probe_media", return_value={"width": 1920, "height": 1080, "duration": 131.0, "fps": 30.0}), \
             patch.object(cc, "_build_upload_filmstrip", return_value=""):
            r = self.client.post(
                "/api/shorts/probe-upload",
                base_url=self.base,
                headers=self.headers,
                json={"video_path": str(fake_mp4)},
            )
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertTrue(body["ok"])
            self.assertTrue(body["is_horizontal"])
            self.assertEqual(body["duration"], 131.0)
            tok = body["preview_token"]

            r_vid = self.client.get(f"/api/shorts/preview-media/{tok}", base_url=self.base)
            self.assertEqual(r_vid.status_code, 200)
            self.assertEqual(r_vid.data, b"fake-mp4-bytes")
            r_vid.close()

            r_bad = self.client.get("/api/shorts/preview-media/nonexistent", base_url=self.base)
            self.assertEqual(r_bad.status_code, 404)

    def test_strip_whisper_prompt_echo_hallucinations(self):
        import cc_glossary as glossary
        # build_whisper_initial_prompt never emits giant comma-separated ticker lists
        prompt = glossary.build_whisper_initial_prompt("Dec MU Earnings")
        self.assertNotIn("Nscale", prompt)
        self.assertNotIn("CoreWeave", prompt)
        self.assertLessEqual(len(prompt), 140)

        poisoned = [
            {"word": "Fundamentals", "start": 0.1, "end": 0.4},
            {"word": "of", "start": 0.4, "end": 0.5},
            {"word": "Investing", "start": 0.5, "end": 0.8},
            {"word": "with", "start": 0.8, "end": 0.9},
            {"word": "Tevis", "start": 0.9, "end": 1.1},
            {"word": "talking", "start": 1.1, "end": 1.3},
            {"word": "to", "start": 1.3, "end": 1.4},
            {"word": "Nscale,", "start": 1.4, "end": 1.7},
            {"word": "Nebius,", "start": 1.7, "end": 2.0},
            {"word": "both", "start": 2.1, "end": 2.3},
            {"word": "exceeded", "start": 2.3, "end": 2.7},
            {"word": "Tevis", "start": 2.8, "end": 3.0},
            {"word": "discussing", "start": 3.0, "end": 3.3},
            {"word": "Nscale,", "start": 3.3, "end": 3.5},
            {"word": "Nebius,", "start": 3.5, "end": 3.7},
            {"word": "CoreWeave,", "start": 3.7, "end": 4.0},
            {"word": "SoFi,", "start": 4.0, "end": 4.2},
            {"word": "guidance.", "start": 4.3, "end": 4.7},
        ]
        cleaned, removed = glossary.strip_prompt_echo_hallucinations(poisoned)
        self.assertEqual([w["word"] for w in cleaned], ["both", "exceeded", "guidance."])
        self.assertEqual(removed, 15)

    def test_motion_density_profiles_scale_beat_volume(self):
        import cc_shorts_director as sdir
        words = [{"word": f"stat{i}", "start": i * 1.5, "end": i * 1.5 + 0.4} for i in range(60)]
        light = sdir._heuristic_direct_short(ticker="MU", title="MU", words=words, total_dur=118.0, motion_density="light")
        every = sdir._heuristic_direct_short(ticker="MU", title="MU", words=words, total_dur=118.0, motion_density="every_stat")
        self.assertLess(len(light["beats"]), len(every["beats"]))
        self.assertGreaterEqual(len(every["beats"]), 25)
        resolved = sdir.resolve_directed_beats(every["beats"], words=words, total_dur=118.0, fallback_ticker="MU", intro_hold_sec=3.5, motion_density="every_stat")
        self.assertGreaterEqual(len(resolved), 25)

    def test_clickhouse_and_coreweave_glossary_merge_atomic(self):
        import cc_glossary as glossary
        sample = [
            {"word": "Click", "start": 0.1, "end": 0.35},
            {"word": "house", "start": 0.36, "end": 0.65},
            {"word": "and", "start": 0.7, "end": 0.85},
            {"word": "Core", "start": 0.9, "end": 1.1},
            {"word": "Weave's", "start": 1.12, "end": 1.45},
            {"word": "versus", "start": 1.5, "end": 1.75},
            {"word": "core", "start": 1.8, "end": 2.0},
            {"word": "we've", "start": 2.02, "end": 2.3},
            {"word": "and", "start": 2.35, "end": 2.5},
            {"word": "Click", "start": 2.55, "end": 2.75},
            {"word": "-house's,", "start": 2.76, "end": 3.1},
        ]
        fixed, n_fix = glossary.apply_glossary_to_words(sample)
        self.assertGreaterEqual(n_fix, 4)
        self.assertEqual(
            [w["word"] for w in fixed],
            ["ClickHouse", "and", "CoreWeave's", "versus", "CoreWeave", "and", "ClickHouse's,"],
        )
        # Merged tokens span full [first.start, second.end] so captions never cut them halfway
        self.assertEqual((fixed[0]["start"], fixed[0]["end"]), (0.1, 0.65))
        self.assertEqual((fixed[2]["start"], fixed[2]["end"]), (0.9, 1.45))

    def test_phonetic_drift_aliases_and_ai_word_patcher(self):
        import cc_glossary as glossary
        # Real Whisper phonetic drift seen in live Shorts
        sample = [
            {"word": "bullish", "start": 0.0, "end": 0.3},
            {"word": "on", "start": 0.3, "end": 0.4},
            {"word": "CoreE's", "start": 0.4, "end": 0.8},
            {"word": "and", "start": 0.8, "end": 0.9},
            {"word": "Core", "start": 0.9, "end": 1.1},
            {"word": "Reef's", "start": 1.1, "end": 1.5},
            {"word": "financing.", "start": 1.5, "end": 2.0},
            {"word": "Click", "start": 2.1, "end": 2.3},
            {"word": "now", "start": 2.3, "end": 2.5},
            {"word": "is", "start": 2.5, "end": 2.7},
            {"word": "just", "start": 2.7, "end": 2.9},
            {"word": "raised", "start": 2.9, "end": 3.2},
            {"word": "money.", "start": 3.2, "end": 3.6},
        ]
        fixed, n_fix = glossary.apply_glossary_to_words(sample)
        self.assertGreaterEqual(n_fix, 3)
        self.assertEqual(
            [w["word"] for w in fixed],
            ["bullish", "on", "CoreWeave's", "and", "CoreWeave's", "financing.", "ClickHouse", "just", "raised", "money."],
        )
        self.assertEqual((fixed[4]["start"], fixed[4]["end"]), (0.9, 1.5))
        self.assertEqual((fixed[6]["start"], fixed[6]["end"]), (2.1, 2.7))

        # Sparse AI context patcher preserves exact 20ms span timestamps on N->1 and N->M edits
        raw_words = [
            {"word": "How", "start": 0.0, "end": 0.2},
            {"word": "is", "start": 0.2, "end": 0.3},
            {"word": "Click", "start": 0.4, "end": 0.7},
            {"word": "now", "start": 0.7, "end": 1.0},
            {"word": "growing?", "start": 1.0, "end": 1.5},
            {"word": "Nebby", "start": 1.6, "end": 2.0},
            {"word": "says", "start": 2.0, "end": 2.4},
            {"word": "like", "start": 2.4, "end": 2.6},
            {"word": "$10B", "start": 2.6, "end": 3.1},
            {"word": "in", "start": 3.1, "end": 3.2},
            {"word": "assets", "start": 3.2, "end": 3.6},
            {"word": "today.", "start": 3.6, "end": 4.0},
        ]
        patched, applied = glossary._apply_word_edits(
            raw_words,
            [
                {"start": 2, "count": 2, "words": ["ClickHouse"]},
                {"start": 5, "count": 2, "words": ["Nebius", "has"]},
            ],
        )
        self.assertEqual(applied, 2)
        self.assertEqual(
            [w["word"] for w in patched],
            ["How", "is", "ClickHouse", "growing?", "Nebius", "has", "like", "$10B", "in", "assets", "today."],
        )
        self.assertEqual((patched[2]["start"], patched[2]["end"]), (0.4, 1.0))
        self.assertEqual(patched[4]["start"], 1.6)
        self.assertEqual(patched[5]["end"], 2.4)

    def test_validate_clip_media_rejects_empty_stub(self):
        import tempfile
        import clipcutter as cc
        with tempfile.TemporaryDirectory() as td:
            stub = Path(td) / "empty_stub.mp4"
            stub.write_bytes(b"\x00" * 1277)
            ok, reason = cc._validate_clip_media(stub)
            self.assertFalse(ok)
            self.assertIn("empty/tiny", reason)

    def test_motion_director_and_audit_prefer_exact_script_numbers(self):
        import cc_motion as mot

        # Tevis casually rounded "5.8%" to "6%" while speaking on camera
        units = [
            {"start": 10.0, "end": 18.0, "keep": True, "text": "The S&P 500 drawdown hit about 6% from the peak."},
        ]
        script = "Historically, the S&P 500 drawdown hit 5.8% from the peak before rebounding."
        prompt = mot.build_director_prompt(units, density="high", script_text=script)
        self.assertIn("5.8%", prompt)
        self.assertIn("EXACT SCRIPT PRECISION RULE", prompt)

        # Fact audit must accept the exact script number 5.8% as grounded (0 warnings/errors)
        cues = [{
            "id": "m_test1",
            "enabled": True,
            "template": "lower_third_stat",
            "label": "S&P 500 Drawdown",
            "start_sec": 10.5,
            "end_sec": 16.5,
            "props": {"headline": "-5.8% Drawdown", "badge": "5.8%"},
        }]
        audit = mot.audit_motion_cues_against_transcript(cues, units, script_text=script)
        self.assertEqual(audit["error_count"], 0)
        self.assertEqual(audit["warning_count"], 0)

    def test_percent_alignment_and_non_clipping_speech_boundaries(self):
        import numpy as np
        import cc_align as al
        import cc_roughcut as rc

        self.assertEqual(al._number_token_to_spoken("6%."), "SIX PERCENT")
        self.assertEqual(al._number_token_to_spoken("4.84%."), "FOUR POINT EIGHT FOUR PERCENT")
        self.assertEqual(al._number_token_to_spoken("-2.7%,"), "MINUS TWO POINT SEVEN PERCENT")
        self.assertEqual(al._number_token_to_spoken("$4.5B."), "FOUR POINT FIVE BILLION")
        self.assertEqual(al._number_token_to_spoken("9th."), "NINTH")
        self.assertEqual(al._number_token_to_spoken("20th."), "TWENTIETH")

        # Synthetic 10ms energy envelope: "six" [0.50-0.80] -> 60ms /p/ dip [0.80-0.86] -> "per-cent" [0.86-1.24] -> silence [1.24-1.80]
        db = np.full(200, -65.0, dtype=np.float32)
        db[50:80] = -20.0   # "six"
        db[86:98] = -22.0   # "per"
        db[101:124] = -18.0 # "cent" (after 30ms intra-word dip)
        th = -38.0

        # _snap_speech_start must NEVER walk forward past t_word when onset is soft
        self.assertEqual(rc._snap_speech_start(db, th, 0.45, 0.0), 0.45)
        # _snap_speech_end must NEVER walk backward AND must rescue "per-cent" across the 60ms /p/ closure
        snapped_end = rc._snap_speech_end(db, th, 0.80, 1.80)
        self.assertGreaterEqual(snapped_end, 1.22)
        self.assertLessEqual(snapped_end, 1.30)

    def test_upload_custom_short_asset_endpoint_and_preview(self):
        import io
        orig_app_dir = cc.APP_DIR
        cc.APP_DIR = Path(self._tmp.name)
        try:
            # 1. Multipart image upload
            r_img = self.client.post(
                "/api/shorts/upload-asset",
                base_url=self.base,
                headers=self.headers,
                data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\nfake-png"), "mu_margin_chart.png")},
                content_type="multipart/form-data",
            )
            self.assertEqual(r_img.status_code, 200)
            img_body = r_img.get_json()
            self.assertTrue(img_body["ok"])
            self.assertEqual(img_body["kind"], "image")
            self.assertTrue(Path(img_body["path"]).is_file())
            self.assertTrue(img_body["preview_url"].startswith("/api/shorts/user-asset/"))

            r_get = self.client.get(img_body["preview_url"], base_url=self.base)
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.data, b"\x89PNG\r\n\x1a\nfake-png")
            r_get.close()

            # 2. Local video path (e.g. DaVinci pre-rendered motion graphic)
            fake_mov = Path(self._tmp.name) / "davinci_callout.mp4"
            fake_mov.write_bytes(b"fake-video-bytes")
            with patch.object(sv, "_probe_media", return_value={"width": 1920, "height": 1080, "duration": 4.2, "fps": 30.0}):
                r_vid = self.client.post(
                    "/api/shorts/upload-asset",
                    base_url=self.base,
                    headers=self.headers,
                    json={"file_path": str(fake_mov)},
                )
            self.assertEqual(r_vid.status_code, 200)
            vid_body = r_vid.get_json()
            self.assertTrue(vid_body["ok"])
            self.assertEqual(vid_body["kind"], "video")
            self.assertAlmostEqual(vid_body["duration"], 4.2, places=1)

            # 3. Unsupported file type rejected
            r_bad = self.client.post(
                "/api/shorts/upload-asset",
                base_url=self.base,
                headers=self.headers,
                data={"file": (io.BytesIO(b"hello"), "notes.txt")},
                content_type="multipart/form-data",
            )
            self.assertEqual(r_bad.status_code, 400)
        finally:
            cc.APP_DIR = orig_app_dir

    def test_shorts_director_custom_assets_research_notes_and_suggested_slots(self):
        import cc_shorts_director as sdir

        words = [
            {"word": "Micron", "start": 0.5, "end": 0.9},
            {"word": "gross", "start": 4.0, "end": 4.3},
            {"word": "margins", "start": 4.3, "end": 4.7},
            {"word": "jumped", "start": 4.7, "end": 5.0},
            {"word": "to", "start": 5.0, "end": 5.2},
            {"word": "6%", "start": 5.2, "end": 5.6},
            {"word": "while", "start": 10.0, "end": 10.3},
            {"word": "HBM", "start": 10.3, "end": 10.7},
            {"word": "revenue", "start": 10.7, "end": 11.2},
            {"word": "hit", "start": 11.2, "end": 11.5},
            {"word": "$14B", "start": 11.5, "end": 12.1},
            {"word": "versus", "start": 19.0, "end": 19.4},
            {"word": "prior", "start": 19.4, "end": 19.8},
            {"word": "guidance", "start": 19.8, "end": 20.4},
            {"word": "today.", "start": 25.0, "end": 25.5},
        ]
        custom_assets = [
            {
                "id": "ua_chart1",
                "kind": "image",
                "filename": "mu_margins.png",
                "path": "/tmp/mu_margins.png",
                "note": "Show when talking about gross margins",
                "fit": "contain",
            },
            {
                "id": "ua_mg2",
                "kind": "video",
                "filename": "hbm_revenue_mg.mp4",
                "path": "/tmp/hbm_revenue_mg.mp4",
                "duration": 3.8,
                "note": "HBM revenue",
                "fit": "cover",
                "audio_mode": "broll_muted",
            },
        ]

        # Prompt includes exact research notes, custom assets, and suggested_slots schema
        prompt = sdir._build_shorts_director_prompt(
            ticker="MU",
            title="MU Earnings",
            total_dur=28.0,
            timed_transcript="[4.00s - 5.60s] gross margins jumped to 6%",
            motion_density="high",
            custom_assets=custom_assets,
            research_notes="Exact gross margin improvement was 5.8% and HBM revenue reached $14.2B.",
        )
        self.assertIn("5.8%", prompt)
        self.assertIn("ua_chart1", prompt)
        self.assertIn("ua_mg2", prompt)
        self.assertIn("suggested_slots", prompt)

        # resolve_directed_beats places LLM-mapped ua_chart1 AND auto-places omitted ua_mg2 with zero overlap
        raw_beats = [
            {
                "kind": "image",
                "asset_id": "ua_chart1",
                "trigger_phrase": "gross margins jumped",
                "start": 4.0,
                "duration_sec": 4.5,
                "purpose": "Show margin chart",
            },
            {
                "kind": "motion",
                "trigger_phrase": "prior guidance",
                "start": 19.0,
                "duration_sec": 5.0,
                "template": "short_stat_punch",
                "props": {"headline": "Beat Guidance", "statNumber": 14.2, "prefix": "$", "suffix": "B"},
            },
        ]
        resolved = sdir.resolve_directed_beats(
            raw_beats,
            words=words,
            total_dur=28.0,
            fallback_ticker="MU",
            intro_hold_sec=3.4,
            motion_density="high",
            custom_assets=custom_assets,
        )
        asset_ids_placed = {b.get("asset_id") for b in resolved if b.get("asset_id")}
        self.assertEqual(asset_ids_placed, {"ua_chart1", "ua_mg2"})
        # Strictly non-overlapping chronological beats
        for prev_b, next_b in zip(resolved, resolved[1:]):
            self.assertLessEqual(prev_b["end"], next_b["start"] + 0.01)

        # Heuristic suggested_slots fallback finds numeric/financial visual-aid moments
        slots = sdir.resolve_suggested_visual_slots([], words=words, total_dur=28.0, intro_hold_sec=3.4, fallback_ticker="MU")
        self.assertGreaterEqual(len(slots), 2)
        self.assertTrue(all(s["start"] >= 3.4 and s["end"] > s["start"] for s in slots))

    def test_cohost_speaker_focus_locks_strictly_to_left_or_right_half(self):
        import cc_face as face

        faces = [
            {"cx": 0.24, "cy": 0.40, "w": 0.16, "h": 0.28, "area": 0.045, "score": 0.95},
            {"cx": 0.76, "cy": 0.42, "w": 0.19, "h": 0.30, "area": 0.057, "score": 0.97},  # larger co-host on right
        ]
        left_only = face._filter_faces_by_focus(faces, "left")
        right_only = face._filter_faces_by_focus(faces, "right")
        self.assertEqual(len(left_only), 1)
        self.assertAlmostEqual(left_only[0]["cx"], 0.24)
        self.assertEqual(len(right_only), 1)
        self.assertAlmostEqual(right_only[0]["cx"], 0.76)

        # Presenter bust crop on 1920x1080 split screen must stay 100% inside left [0..960] or right [960..1920]
        lx, ly, lcw, lch = sv._compute_presenter_bust_crop(
            1920, 1080, {"detected": True, "cx": 0.24}, aspect_w_over_h=0.92, speaker_focus="left"
        )
        self.assertGreaterEqual(lx, 0)
        self.assertLessEqual(lx + lcw, 960)

        rx, ry, rcw, rch = sv._compute_presenter_bust_crop(
            1920, 1080, {"detected": True, "cx": 0.76}, aspect_w_over_h=0.92, speaker_focus="right"
        )
        self.assertGreaterEqual(rx, 960)
        self.assertLessEqual(rx + rcw, 1920)

    def test_custom_assets_only_mode_and_alpha_royal_navy_composite(self):
        import cc_shorts_director as sdir
        from PIL import Image

        words = [
            {"word": "Intro", "start": 0.5, "end": 1.0},
            {"word": "Here", "start": 7.0, "end": 7.3},
            {"word": "is", "start": 7.3, "end": 7.5},
            {"word": "our", "start": 7.5, "end": 7.7},
            {"word": "margin", "start": 7.7, "end": 8.2},
            {"word": "chart", "start": 8.2, "end": 8.6},
            {"word": "today.", "start": 25.0, "end": 25.6},
        ]
        assets = [
            {
                "id": "ua_mg1",
                "kind": "video",
                "filename": "margin_chart.mov",
                "path": "/tmp/margin_chart.mov",
                "duration": 4.0,
                "note": "margin chart",
                "fit": "contain",
            }
        ]
        raw = [
            {"kind": "motion", "trigger_phrase": "Intro", "start": 3.5, "duration_sec": 3.0, "template": "short_stat_punch", "props": {}},
            {"kind": "video", "asset_id": "ua_mg1", "trigger_phrase": "margin chart", "start": 7.7, "duration_sec": 4.0},
        ]
        resolved = sdir.resolve_directed_beats(
            raw,
            words=words,
            total_dur=28.0,
            intro_hold_sec=3.4,
            custom_assets=assets,
            custom_assets_only=True,
        )
        # Strictly ONLY the uploaded asset — zero Remotion motion beats, fired at exact spoken trigger & natural duration!
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0]["kind"], "video")
        self.assertEqual(resolved[0]["asset_id"], "ua_mg1")
        self.assertAlmostEqual(resolved[0]["start"], 7.7, places=1)
        self.assertAlmostEqual(resolved[0]["end"], 11.7, places=1)

        # Verify transparent RGBA image beat composites onto Royal Navy #050B2F (not black!) without FFmpeg filter errors
        rgba_png = Path(self._tmp.name) / "transparent_overlay.png"
        im = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
        # Draw a solid gold center rectangle
        for y in range(120, 240):
            for x in range(200, 440):
                im.putpixel((x, y), (243, 204, 126, 255))
        im.save(rgba_png)
        out_mp4_target = Path(self._tmp.name) / "alpha_beat_out.mp4"
        out_mp4, has_a = sv._normalize_beat_media(
            {"id": "img_alpha", "kind": "image", "image_path": str(rgba_png), "fit": "contain"},
            target_w=540,
            target_h=960,
            dur_sec=1.0,
            out_mp4=out_mp4_target,
            fps=15,
            rendered_motion_map={},
        )
        self.assertFalse(has_a)
        self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 1000)

    def test_motion_batch_download_zip_and_open_folder(self):
        import io
        import json
        import zipfile

        orig_rc_cache = cc.ROUGHCUT_CACHE_DIR
        cc.ROUGHCUT_CACHE_DIR = Path(self._tmp.name) / "rc_cache"
        job_id = "job_batch_dl"
        out_dir = cc.ROUGHCUT_CACHE_DIR / job_id / "motion"
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            mov1 = out_dir / "m_1.mov"
            mp42 = out_dir / "m_2.mp4"
            mov1.write_bytes(b"fake-mov-1" * 1500)
            mp42.write_bytes(b"fake-mp4-2" * 1500)
            png1 = out_dir / "m_1_still.png"
            png1.write_bytes(b"\x89PNG\r\n\x1a\nstill-1")

            motion_doc = {
                "cues": [
                    {"id": "m_1", "template": "lower_third_stat", "props": {"headline": "Margins up"}, "enabled": True, "status": "rendered", "start_sec": 8.0, "label": "Gross Margin", "rendered_path": str(mov1), "transparent": True},
                    {"id": "m_2", "template": "stat_hero", "user_custom": True, "enabled": True, "status": "rendered", "start_sec": 22.0, "label": "Revenue Jump", "rendered_path": str(mp42), "transparent": False},
                    {"id": "m_3", "template": "stat_hero", "enabled": False, "status": "rendered", "start_sec": 30.0, "label": "Disabled Cue", "rendered_path": str(mp42)},
                ]
            }
            with cc.with_db() as conn:
                conn.execute(
                    "INSERT INTO roughcut_jobs (id, video_path, video_filename, status, motion_json) VALUES (?, ?, ?, ?, ?)",
                    (job_id, "/tmp/demo.mp4", "MU_Earnings_Cut.mp4", "ready", json.dumps(motion_doc)),
                )
                conn.commit()

            # 1. Batch video clips ZIP (chronological, enabled-only)
            r_vid = self.client.get(f"/api/roughcut/jobs/{job_id}/motion/download-all?format=video", base_url=self.base)
            self.assertEqual(r_vid.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(r_vid.data), "r") as zf:
                names = zf.namelist()
                self.assertEqual(names, ["01_00m08s_Gross_Margin.mov", "02_00m22s_Revenue_Jump.mp4"])
                self.assertEqual(zf.read(names[0]), b"fake-mov-1" * 1500)
                self.assertEqual(zf.read(names[1]), b"fake-mp4-2" * 1500)
            r_vid.close()

            # 2. Batch PNG stills ZIP
            with patch.object(cc.mot, "extract_motion_cue_still_png", return_value=png1):
                r_png = self.client.get(f"/api/roughcut/jobs/{job_id}/motion/download-all?format=png", base_url=self.base)
                self.assertEqual(r_png.status_code, 200)
                with zipfile.ZipFile(io.BytesIO(r_png.data), "r") as zf:
                    self.assertEqual(zf.namelist(), ["01_00m08s_Gross_Margin.png", "02_00m22s_Revenue_Jump.png"])
                r_png.close()

            # 3. Open folder endpoint
            cc.app.config["TESTING"] = True
            r_open = self.client.post(f"/api/roughcut/jobs/{job_id}/motion/open-folder", base_url=self.base, headers=self.headers)
            self.assertEqual(r_open.status_code, 200)
            self.assertTrue(r_open.get_json()["ok"])
        finally:
            cc.ROUGHCUT_CACHE_DIR = orig_rc_cache

    def test_shorts_export_fcpxml_async_endpoint(self):
        fake_res = {
            "ok": True,
            "fcpxml_path": "/tmp/demo.fcpxml",
            "tracks": {"v2_clips_count": 3},
        }
        cc.app.config["TESTING"] = True
        with patch.object(shorts_eng, "export_short_job_fcpxml", return_value=fake_res):
            r = self.client.post(
                "/api/shorts/jobs/sh_demo123/export-fcpxml",
                base_url=self.base,
                headers=self.headers,
                json={"reveal_finder": False, "async": True},
            )
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertTrue(body["ok"])
            self.assertTrue(body["async"])
            self.assertTrue(body["task_id"].startswith("bg_"))


if __name__ == "__main__":
    unittest.main()
