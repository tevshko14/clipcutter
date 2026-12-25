"""Automated QA test suite for ClipCutter Vertical Shorts Engine (Milestone 1)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cc_short_video as sv


def _make_synthetic_clip(out_mp4: Path, color: str = "0x00b140", dur: float = 2.0, w: int = 1280, h: int = 720):
    """Generate a fast synthetic H.264 + AAC test video via FFmpeg lavfi."""
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}:r=30:d={dur:.2f}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={dur:.2f}",
        "-vf", f"drawbox=x={w//3}:y={h//4}:w={w//3}:h={h*3//4}:color=#223355:t=fill",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0 and out_mp4.is_file(), f"Synthetic clip failed: {res.stderr}"


class TestShortsEngineM1(unittest.TestCase):
    def test_status_and_layout_registry(self):
        st = sv.get_short_video_status()
        self.assertTrue(st["ffmpeg_available"])
        self.assertTrue(st["remotion_shorts_ready"])
        self.assertEqual(set(st["layouts"]), set(sv.VALID_SHORT_LAYOUTS))
        self.assertEqual(len(st["layouts"]), 5)
        self.assertEqual(set(st["templates"]), sv.VALID_SHORT_TEMPLATES)
        self.assertEqual(len(st["templates"]), 16)
        self.assertIn("short_drawdown_chart", sv.VALID_SHORT_TEMPLATES)

    def test_safe_zone_caption_y_bounds(self):
        for layout in sv.VALID_SHORT_LAYOUTS:
            cy = sv._default_caption_y_for_layout(layout)
            self.assertGreaterEqual(cy, 880, f"{layout} caption_y too high: {cy}")
            self.assertLessEqual(cy, 1460, f"{layout} caption_y intrudes into bottom platform UI: {cy}")

    def test_presenter_bust_crop_bounds_and_parity(self):
        for cx in (0.12, 0.50, 0.88):
            x, y, cw, ch = sv._compute_presenter_bust_crop(1920, 1080, {"detected": True, "cx": cx})
            self.assertEqual(x % 2, 0)
            self.assertEqual(cw % 2, 0)
            self.assertEqual(ch % 2, 0)
            self.assertGreaterEqual(x, 0)
            self.assertLessEqual(x + cw, 1920)
            self.assertEqual(y, 0)
            self.assertEqual(ch, 1080)

    def test_exhibit_local_image_inlining(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "chart.png"
            Image.new("RGB", (64, 48), (12, 24, 56)).save(img_p, "PNG")
            enriched = sv._enrich_short_cue_props("short_exhibit_frame", {"imageUrl": str(img_p)})
            self.assertTrue(str(enriched["imageUrl"]).startswith("data:image/png;base64,"))

    def test_physical_chromakey_alpha_matting(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "gs.mp4"
            out_mov = td_p / "keyed.mov"
            _make_synthetic_clip(src, color="0x00b140", dur=1.2, w=1280, h=720)
            meta = sv.matte_presenter_video(src, out_mov, matting_mode="chromakey", target_h=540)
            self.assertTrue(meta["ok"])
            self.assertEqual(meta["engine"], "ffmpeg-chromakey")
            self.assertTrue(out_mov.is_file())
            self.assertGreater(out_mov.stat().st_size, 5_000)

    def test_dual_host_stack_1080x1920(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "split.mp4"
            out_mp4 = td_p / "stacked.mp4"
            _make_synthetic_clip(src, color="0x112244", dur=1.5, w=1280, h=720)
            sv._build_dual_host_stack_video(src, out_mp4)
            info = sv._probe_media(out_mp4)
            self.assertEqual((info["width"], info["height"]), (1080, 1920))
            self.assertTrue(info["has_audio"])

    def test_split_screen_external_video_insert_compose(self):
        """End-to-end compose of split_media_top with an external video insert (no captions/Remotion needed for fast CI)."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "speaker.mp4"
            ext = td_p / "broll.mp4"
            out_mp4 = td_p / "short_split.mp4"
            _make_synthetic_clip(src, color="0x1a2744", dur=2.2, w=1280, h=720)
            _make_synthetic_clip(ext, color="0x442211", dur=2.2, w=1280, h=720)

            res = sv.compose_vertical_short(
                {
                    "source_video": str(src),
                    "segments": [{"start": 0.0, "end": 2.0}],
                    "layout": "split_media_top",
                    "caption_style": "off",
                    "beats": [
                        {
                            "id": "ext1",
                            "start": 0.0,
                            "end": 2.0,
                            "kind": "video",
                            "video_path": str(ext),
                            "audio_mode": "broll_muted",
                        }
                    ],
                },
                out_mp4,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["size"], [1080, 1920])
            self.assertGreaterEqual(res["duration_sec"], 1.7)
            self.assertTrue(out_mp4.is_file())


class TestShortsPipelineM2(unittest.TestCase):
    """Milestone 2 QA tests: Companion Short PDF, Active-Speaker Lip Tracking, Short Miner, 9:16 FCPXML, Flask API."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp_root = Path(cls._tmp.name)

        import cc_db
        import cc_shorts
        import clipcutter

        cls.db = cc_db
        cls.shorts = cc_shorts
        cls.app = clipcutter.app

        cls._orig = {
            "db_path": cc_db.DB_PATH,
            "shorts_out": cc_shorts.SHORTS_OUT_DIR,
            "shorts_cache": cc_shorts.SHORTS_CACHE_DIR,
        }
        cc_db.DB_PATH = cls.tmp_root / "test_shorts.db"
        cc_shorts.SHORTS_OUT_DIR = cls.tmp_root / "shorts_out"
        cc_shorts.SHORTS_CACHE_DIR = cls.tmp_root / "shorts_cache"
        cc_db.init_db()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.db.DB_PATH = cls._orig["db_path"]
        cls.shorts.SHORTS_OUT_DIR = cls._orig["shorts_out"]
        cls.shorts.SHORTS_CACHE_DIR = cls._orig["shorts_cache"]
        cls._tmp.cleanup()

    def test_companion_short_script_stats_and_pdf_appendix(self):
        import cc_producer as prod

        neon_brand = Path("/Users/Tevis_1/Claude Projects/NeonProject/brand_engine")
        if str(neon_brand) not in sys.path:
            sys.path.insert(0, str(neon_brand))
        import build_video_kit as bvk

        long_body = (
            "## HOOK\nSoFi just crossed ten million members and Wall Street still prices it like a bank.\n"
            "[VISUAL: Chart — SoFi member growth]\n\n"
            "## SETUP\nRevenue jumped thirty percent year over year while deposits climbed rapidly.\n"
        )
        comp_block = (
            "\n## COMPANION SHORT\n"
            "### OPTION A — 50s Companion Short\n"
            "Wall Street keeps calling SoFi a regional bank, yet fee revenue just surged forty percent.\n"
            "### OPTION B — 5s Hook Bridge\n"
            "Here is the single SoFi number Wall Street missed this quarter.\n"
        )

        # Producer word count must NOT be inflated by the Companion Short appendix
        stats_long = prod.compute_script_stats(long_body)
        stats_both = prod.compute_script_stats(long_body + comp_block)
        self.assertEqual(stats_long["word_count"], stats_both["word_count"])
        self.assertGreater(stats_long["word_count"], 15)

        # build_video_kit splits the Companion Short section cleanly and renders appendix HTML
        main_md, comp_md = bvk.split_companion_short_section(long_body + comp_block)
        self.assertNotIn("COMPANION SHORT", main_md)
        self.assertIn("OPTION A", comp_md)
        comp_html = bvk._build_companion_short_html(
            {
                "title": "SoFi Fee Revenue Surge",
                "recommended_layout": "presenter_cutout",
                "script_50s": "Wall Street calls SoFi a bank, yet fee revenue just surged 40%.",
                "hook_bridge_5s": "Here is the one SoFi number Wall Street missed.",
            },
            comp_md,
            dark_mode=False,
        )
        self.assertIn("SAME-SESSION VERTICAL SHORTS CAPTURE", comp_html)
        self.assertIn("OPTION A", comp_html)
        self.assertIn("OPTION B", comp_html)
        self.assertIn("StreamYard", comp_html)

    def test_active_speaker_mouth_motion_switch_and_hysteresis(self):
        import numpy as np
        import cc_face as face_tracker

        left_face = {"x": 0.15, "y": 0.25, "w": 0.20, "h": 0.40, "cx": 0.25, "cy": 0.45, "area": 0.08, "score": 0.95}
        right_face = {"x": 0.65, "y": 0.25, "w": 0.20, "h": 0.40, "cx": 0.75, "cy": 0.45, "area": 0.08, "score": 0.95}
        faces = [left_face, right_face]

        def _make_frame(left_mouth_val: int, right_mouth_val: int) -> np.ndarray:
            img = np.full((180, 320, 3), 40, dtype=np.uint8)
            # Left mouth ROI (~x: 62..98, y: 88..111) — inner lip bar changes contrast when speaking
            img[94:102, 70:90] = left_mouth_val
            # Right mouth ROI (~x: 222..258, y: 88..111)
            img[94:102, 230:250] = right_mouth_val
            return img

        tracks = {}
        # Prime baseline patches at t=0.0
        _, slot, sw_t, switched = face_tracker._select_active_speaker_face(
            faces, _make_frame(40, 40), tracks, t_sec=0.0, active_slot=None, last_switch_t=0.0, min_hold_sec=1.4
        )
        # Left speaks across t=0.3 -> locks to L
        sel, slot, sw_t, _ = face_tracker._select_active_speaker_face(
            faces, _make_frame(220, 40), tracks, t_sec=0.3, active_slot=slot, last_switch_t=sw_t, min_hold_sec=1.4
        )
        sel, slot, sw_t, _ = face_tracker._select_active_speaker_face(
            faces, _make_frame(40, 40), tracks, t_sec=0.6, active_slot=slot, last_switch_t=sw_t, min_hold_sec=1.4
        )
        self.assertEqual(slot, "L")
        self.assertAlmostEqual(sel["cx"], 0.25)

        # Right spikes briefly at t=0.9 (within 1.4s hold) -> MUST hold on L
        _, slot_hold, sw_t, switched_early = face_tracker._select_active_speaker_face(
            faces, _make_frame(40, 230), tracks, t_sec=0.9, active_slot=slot, last_switch_t=sw_t, min_hold_sec=1.4
        )
        self.assertEqual(slot_hold, "L")
        self.assertFalse(switched_early)

        # Right speaks continuously past hold window (t=2.2..2.8) -> switches cleanly to R!
        did_switch_to_r = False
        for t_s, r_val in [(2.2, 40), (2.5, 235), (2.8, 40)]:
            sel, slot, sw_t, did_sw = face_tracker._select_active_speaker_face(
                faces, _make_frame(40, r_val), tracks, t_sec=t_s, active_slot=slot, last_switch_t=sw_t, min_hold_sec=1.4
            )
            if did_sw:
                did_switch_to_r = True
        self.assertEqual(slot, "R")
        self.assertAlmostEqual(sel["cx"], 0.75)
        self.assertTrue(did_switch_to_r)

    def test_word_remap_srt_and_1080x1920_fcpxml(self):
        import xml.etree.ElementTree as ET

        words = [
            {"word": "SoFi", "start": 10.1, "end": 10.4},
            {"word": "grew", "start": 10.5, "end": 10.8},
            {"word": "thirty", "start": 25.2, "end": 25.6},
            {"word": "percent.", "start": 25.7, "end": 26.1},
        ]
        segs = [{"start": 10.0, "end": 12.0}, {"start": 25.0, "end": 27.0}]
        remapped = self.shorts.remap_words_for_segments(words, segs)
        self.assertEqual(len(remapped), 4)
        self.assertAlmostEqual(remapped[0]["start"], 0.1, places=2)
        self.assertAlmostEqual(remapped[2]["start"], 2.2, places=2)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            srt_p = Path(self.shorts.export_short_srt(remapped, td_p / "short.srt"))
            self.assertTrue(srt_p.is_file())
            srt_txt = srt_p.read_text(encoding="utf-8")
            self.assertIn("00:00:00,100 -->", srt_txt)
            self.assertIn("SoFi grew", srt_txt)

            base_vid = td_p / "base.mp4"
            v2_ov = td_p / "card.mov"
            v3_cap = td_p / "captions.mov"
            base_vid.write_bytes(b"fake")
            v2_ov.write_bytes(b"fake")
            v3_cap.write_bytes(b"fake")

            xml_p = Path(
                self.shorts.export_short_fcpxml(
                    base_video_path=base_vid,
                    duration_sec=4.0,
                    out_fcpxml=td_p / "short_916.fcpxml",
                    timeline_name="SOFI Test Short",
                    v2_overlays=[{"file_path": str(v2_ov), "start": 1.0, "end": 3.0}],
                    v3_captions_mov=v3_cap,
                )
            )
            self.assertTrue(xml_p.is_file())
            root = ET.fromstring(xml_p.read_text(encoding="utf-8"))
            fmt = root.find("./resources/format")
            self.assertEqual(fmt.attrib["width"], "1080")
            self.assertEqual(fmt.attrib["height"], "1920")
            base_asset = root.find("./resources/asset[@id='r2']")
            self.assertEqual(base_asset.attrib["hasVideo"], "1")
            self.assertEqual(base_asset.attrib["hasAudio"], "1")
            lanes = [el.attrib.get("lane") for el in root.findall(".//spine/asset-clip/asset-clip")]
            self.assertIn("1", lanes)
            self.assertIn("2", lanes)

    def test_short_miner_roughcut_clip_and_flask_api(self):
        import json

        src_mp4 = self.tmp_root / "studio_sofi.mp4"
        _make_synthetic_clip(src_mp4, color="0x112233", dur=3.0, w=1280, h=720)

        # Build a realistic multi-unit Rough Cut record in isolated DB
        units = []
        t = 0.0
        for i in range(6):
            text = (
                f"SoFi just posted {30 + i}% fee revenue growth while Wall Street still prices it like a legacy bank "
                f"and deposits grew by ${i + 2} billion this quarter alone."
            )
            words = []
            wt = t
            for tok in text.split():
                words.append({"word": tok, "start": round(wt, 3), "end": round(wt + 0.35, 3)})
                wt += 0.38
            units.append({"id": f"u{i}", "keep": True, "start": round(t, 3), "end": round(wt, 3), "text": text, "words": words})
            t = wt + 0.2

        with self.db.with_db() as conn:
            conn.execute(
                "INSERT INTO roughcut_jobs (id, video_path, cfr_path, status, analysis_json) VALUES (?, ?, ?, 'done', ?)",
                ("rc_test_1", str(src_mp4), str(src_mp4), json.dumps({"units": units})),
            )
            conn.commit()

        # 1. GET /api/shorts/status
        r_st = self.client.get("/api/shorts/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.get_json()["ok"])

        # 2. POST /api/shorts/mine/roughcut/rc_test_1 (offline heuristic mode for deterministic CI)
        r_mine = self.client.post("/api/shorts/mine/roughcut/rc_test_1", json={"count": 2, "use_llm": False})
        self.assertEqual(r_mine.status_code, 200)
        mined = r_mine.get_json()
        self.assertTrue(mined["ok"])
        self.assertGreaterEqual(mined["count"], 1)
        job = mined["jobs"][0]
        short_id = job["id"]
        self.assertEqual(job["source_kind"], "roughcut")
        self.assertGreaterEqual(len(job["spec"]["segments"]), 1)
        self.assertGreaterEqual(len(job["spec"]["words"]), 5)

        # 3. GET /api/shorts/jobs & PUT /api/shorts/jobs/<id>
        self.assertFalse(any(j["id"] == short_id for j in self.client.get("/api/shorts/jobs").get_json()["jobs"]))  # waits for his yes
        r_list = self.client.get("/api/shorts/jobs?source_kind=roughcut&lifecycle_stage=idea")
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(any(j["id"] == short_id for j in r_list.get_json()["jobs"]))

        r_upd = self.client.put(
            f"/api/shorts/jobs/{short_id}",
            json={"layout": "split_media_top", "posted_yt": 1, "posted_ig": 1},
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.get_json()["job"]["layout"], "split_media_top")
        self.assertEqual(r_upd.get_json()["job"]["posted_yt"], 1)

        # 4. POST /api/shorts/jobs/<id>/export-fcpxml (must NEVER launch DaVinci Resolve!)
        r_xml = self.client.post(f"/api/shorts/jobs/{short_id}/export-fcpxml")
        self.assertEqual(r_xml.status_code, 200)
        xml_res = r_xml.get_json()
        self.assertTrue(xml_res["ok"])
        self.assertFalse((xml_res.get("resolve") or {}).get("opened", False))
        self.assertTrue(Path(xml_res["fcpxml_path"]).is_file())
        self.assertTrue(Path(xml_res["srt_path"]).is_file())

        # 5. Multi-host clip mining recommends dual_host_stack + DeepFilterNet3 clean_voice=True
        clip_mine = self.shorts.mine_shorts_from_units(
            source_kind="clip",
            source_id="clip_demo_1",
            source_video=str(src_mp4),
            units=units,
            all_words=[w for u in units for w in u["words"]],
            ticker="SOFI",
            topic="Bootleg Weekly SoFi Debate",
            count=1,
            is_multi_host=True,
            clean_voice=True,
            use_llm=False,
        )
        self.assertEqual(clip_mine["count"], 1)
        cjob = clip_mine["jobs"][0]
        self.assertEqual(cjob["layout"], "dual_host_stack")
        self.assertTrue(cjob["spec"]["clean_voice"])

        # 6. DELETE /api/shorts/jobs/<id>
        r_del = self.client.delete(f"/api/shorts/jobs/{short_id}")
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(self.client.get(f"/api/shorts/jobs/{short_id}").status_code, 404)


class TestShortsPackagingAndCoverM3(unittest.TestCase):
    """Milestone 3 QA tests: 3-Platform Shorts Packaging Pack + 9:16 Cover Studio with IG 4:5 Safe Zone."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp_root = Path(cls._tmp.name)

        import cc_db
        import cc_shorts
        import cc_title_lab
        import cc_thumbnail_studio
        import clipcutter

        cls.db = cc_db
        cls.shorts = cc_shorts
        cls.tlab = cc_title_lab
        cls.tstudio = cc_thumbnail_studio
        cls.app = clipcutter.app

        cls._orig = {
            "db_path": cc_db.DB_PATH,
            "shorts_out": cc_shorts.SHORTS_OUT_DIR,
            "shorts_cache": cc_shorts.SHORTS_CACHE_DIR,
            "short_covers_dir": cc_thumbnail_studio.SHORT_COVERS_DIR,
        }
        cc_db.DB_PATH = cls.tmp_root / "test_shorts_m3.db"
        cc_shorts.SHORTS_OUT_DIR = cls.tmp_root / "shorts_out"
        cc_shorts.SHORTS_CACHE_DIR = cls.tmp_root / "shorts_cache"
        cc_thumbnail_studio.SHORT_COVERS_DIR = cls.tmp_root / "short_covers"
        cc_thumbnail_studio.SHORT_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        cc_db.init_db()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.db.DB_PATH = cls._orig["db_path"]
        cls.shorts.SHORTS_OUT_DIR = cls._orig["shorts_out"]
        cls.shorts.SHORTS_CACHE_DIR = cls._orig["shorts_cache"]
        cls.tstudio.SHORT_COVERS_DIR = cls._orig["short_covers_dir"]
        cls._tmp.cleanup()

    def test_short_title_playbook_scoring_rules(self):
        strong = self.tlab.score_short_title("I Bought $25K of SOFI After +40% Fee Surge", ticker="SOFI")
        self.assertGreaterEqual(strong["score"], 88)
        self.assertIn(strong["grade"], ("A", "A+"))

        bad_serial = self.tlab.score_short_title("Why SOFI Stock Should You Buy Part 2 🚀🔥", ticker="SOFI")
        self.assertLess(bad_serial["score"], 50)
        failed_rules = [c["rule"] for c in bad_serial["checks"] if not c["ok"]]
        self.assertTrue(any("Part 1/2/3" in r for r in failed_rules))
        self.assertTrue(any("emoji" in r.lower() for r in failed_rules))

    def test_3platform_packaging_pack_offline(self):
        pack = self.tlab.generate_shorts_packaging_pack(
            transcript="SoFi just posted 40% fee-based revenue growth to $320 million while Wall Street still prices it like a legacy bank.",
            ticker="SOFI",
            topic="SoFi Fee Surge",
            hook_line="Wall Street keeps calling SoFi a bank, yet fee revenue surged 40%.",
            long_form_url="https://youtu.be/demo123",
            use_llm=False,
        )
        self.assertTrue(pack["ok"])
        self.assertGreaterEqual(len(pack["youtube_shorts"]["titles"]), 3)
        self.assertIn("#Shorts", pack["youtube_shorts"]["description"])
        self.assertIn("https://youtu.be/demo123", pack["youtube_shorts"]["description"])
        self.assertTrue(pack["youtube_shorts"]["pinned_comment"])
        self.assertGreaterEqual(len(pack["instagram_reels"]["hashtags"]), 3)
        self.assertLessEqual(len(pack["instagram_reels"]["cover_headline"].split()), 5)
        self.assertGreaterEqual(len(pack["tiktok"]["search_keywords"]), 2)
        self.assertTrue(pack["cover_brief"]["headline"])

    def test_916_cover_renderer_and_ig45_safe_zone(self):
        from PIL import Image, ImageDraw

        # Create a synthetic transparent RGBA headshot
        hs = self.tmp_root / "fake_headshot.png"
        im = Image.new("RGBA", (600, 700), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([180, 40, 420, 320], fill=(210, 175, 150, 255))
        d.rectangle([80, 320, 520, 700], fill=(20, 32, 60, 255))
        im.save(hs, "PNG")

        res = self.tstudio.render_short_cover_916(
            headline="WALL ST MISSED THIS",
            ticker="SOFI",
            kicker="Q3 EARNINGS",
            stat_badge="+40% FEES",
            sentiment="bull",
            palette_id="royal_navy_gold",
            headshot_path=str(hs),
            include_sparkline=False,
            out_dir=self.tmp_root / "cov_out",
            stem="sofi_qa",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["dimensions"], [1080, 1920])
        self.assertTrue(res["audit"]["ig_45_safe"])
        self.assertTrue(res["audit"]["mobile_legible"])
        _, y0, _, y1 = res["audit"]["headline_bbox"]
        self.assertGreaterEqual(y0, self.tstudio.IG_45_TOP)
        self.assertLessEqual(y1, self.tstudio.IG_45_BOTTOM)

        with Image.open(res["cover_916_path"]) as c916:
            self.assertEqual(c916.size, (1080, 1920))
        with Image.open(res["cover_ig45_path"]) as c45:
            self.assertEqual(c45.size, (1080, 1350))
        with Image.open(res["cover_guide_path"]) as cgd:
            self.assertEqual(cgd.size, (1080, 1920))

    def test_flask_shorts_packaging_cover_and_score_routes(self):
        # 1. Score-title endpoint
        r_sc = self.client.post(
            "/api/shorts/score-title",
            json={"title": "SOFI: +40% Fee Surge Wall Street Missed", "ticker": "SOFI"},
        )
        self.assertEqual(r_sc.status_code, 200)
        self.assertGreaterEqual(r_sc.get_json()["score"], 80)

        # 2. Create Short job -> generate 3-platform packaging -> render 9:16 cover -> fetch all 3 image variants
        job = self.shorts.create_short_job(
            source_kind="companion",
            ticker="SOFI",
            title="SoFi Q3 Fee Revenue Surge",
            spec={"hook_line": "SoFi grew fee revenue 40% to $320M this quarter."},
        )
        sid = job["id"]

        r_pkg = self.client.post(f"/api/shorts/jobs/{sid}/package", json={"use_llm": False})
        self.assertEqual(r_pkg.status_code, 200)
        pkg_data = r_pkg.get_json()
        self.assertTrue(pkg_data["ok"])
        self.assertIn("youtube_shorts", pkg_data["packaging"])
        self.assertIn("instagram_reels", pkg_data["packaging"])
        self.assertIn("tiktok", pkg_data["packaging"])

        r_cov = self.client.post(
            f"/api/shorts/jobs/{sid}/cover",
            json={"headline": "WALL ST MISSED THIS", "stat_badge": "+40% FEES", "include_sparkline": False},
        )
        self.assertEqual(r_cov.status_code, 200)
        self.assertTrue(r_cov.get_json()["cover"]["audit"]["ig_45_safe"])

        for variant in ("916", "ig45", "guide"):
            r_img = self.client.get(f"/api/shorts/jobs/{sid}/cover-image?variant={variant}")
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.mimetype, "image/png")
            self.assertGreater(len(r_img.data), 5_000)

        # 3. Verify Source Library endpoint (/api/shorts/sources) returns structured clips/roughcuts/projects/palettes
        r_src = self.client.get("/api/shorts/sources")
        self.assertEqual(r_src.status_code, 200)
        src_data = r_src.get_json()
        self.assertTrue(src_data["ok"])
        self.assertIn("clips", src_data)
        self.assertIn("roughcuts", src_data)
        self.assertIn("projects", src_data)
        self.assertGreaterEqual(len(src_data["palettes"]), 5)

    def test_ai_shorts_producer_outtake_guard_tightener_and_director_routes(self):
        import cc_shorts_director as sdir

        # 1. Strict Rough Cut Outtake Elimination Guard
        rc_job = {
            "analysis_json": (
                '{"units": ['
                '{"keep": true, "start": 10.0, "end": 18.0},'
                '{"keep": false, "start": 18.0, "end": 26.0},'
                '{"keep": true, "start": 26.0, "end": 36.0}'
                ']}'
            )
        }
        kept = sdir.extract_kept_timeline_spans(rc_job)
        self.assertEqual(len(kept), 2)
        # Candidate spanning 12..34 MUST carve out the 18..26 outtake!
        clipped = sdir.clip_segments_to_kept_spans([{"start": 12.0, "end": 34.0}], kept)
        self.assertEqual(len(clipped), 2)
        self.assertAlmostEqual(clipped[0]["end"], 18.0, places=2)
        self.assertAlmostEqual(clipped[1]["start"], 26.0, places=2)

        # 2. Surgical WhisperX Pause & Filler Tightener
        words = [
            {"word": "SoFi", "start": 10.0, "end": 10.3},
            {"word": "um", "start": 10.4, "end": 10.6},
            {"word": "grew", "start": 10.7, "end": 11.0},
            {"word": "that", "start": 11.1, "end": 11.3},
            {"word": "that", "start": 11.35, "end": 11.55},  # duplicate stutter
            {"word": "revenue", "start": 11.7, "end": 12.1},
            # 1.2s dead pause between two kept words -> must be trimmed!
            {"word": "40%", "start": 13.3, "end": 13.9},
        ]
        ti = sdir.tighten_short_words_and_spans(words, [{"start": 10.0, "end": 14.0}])
        self.assertEqual(ti["fillers_removed"], 2)  # "um" + stutter "that"
        self.assertGreaterEqual(ti["pauses_trimmed"], 1)
        self.assertLess(ti["tight_dur_sec"], ti["raw_dur_sec"] - 1.0)
        kept_toks = [w["word"] for w in ti["tight_words"]]
        self.assertNotIn("um", kept_toks)
        self.assertEqual(kept_toks.count("that"), 1)

        # 3. WhisperX Trigger-Phrase Word Matching
        mt, hit = sdir.match_trigger_phrase_to_words("revenue 40%", ti["tight_words"])
        self.assertTrue(hit)
        self.assertGreater(mt, 0.5)

        # 4. Live Flask /direct and /tighten routes
        job = self.shorts.create_short_job(
            source_kind="companion",
            ticker="SOFI",
            title="SoFi Plus $120M Catalyst",
            spec={
                "segments": [{"start": 0.0, "end": 28.0}],
                "words": [
                    {"word": "Anthony", "start": 0.2, "end": 0.6},
                    {"word": "Noto", "start": 0.7, "end": 1.1},
                    {"word": "targets", "start": 1.2, "end": 1.6},
                    {"word": "one", "start": 5.0, "end": 5.3},
                    {"word": "million", "start": 5.4, "end": 5.9},
                    {"word": "users", "start": 6.0, "end": 6.4},
                    {"word": "$120M", "start": 12.0, "end": 12.6},
                    {"word": "revenue", "start": 12.7, "end": 13.2},
                    {"word": "Amazon", "start": 20.0, "end": 20.5},
                    {"word": "Prime", "start": 20.6, "end": 21.1},
                ],
            },
        )
        sid = job["id"]
        r_dir = self.client.post(f"/api/shorts/jobs/{sid}/direct", json={"use_llm": False})
        self.assertEqual(r_dir.status_code, 200)
        dres = r_dir.get_json()
        self.assertTrue(dres["ok"])
        self.assertGreaterEqual(dres["producer_brief"]["overall_score"], 70)
        beats = dres["job"]["spec"]["beats"]
        self.assertGreaterEqual(len(beats), 3)
        # Zero overlapping beats & no consecutive duplicate templates
        for i in range(1, len(beats)):
            self.assertGreaterEqual(beats[i]["start"], beats[i - 1]["end"] - 0.05)
            self.assertNotEqual(beats[i]["template"], beats[i - 1]["template"])

        r_tog = self.client.post(f"/api/shorts/jobs/{sid}/tighten", json={"tighten": False})
        self.assertEqual(r_tog.status_code, 200)
        self.assertFalse(r_tog.get_json()["tightened_mode"])

    def test_concurrent_mining_and_transcribe_serialization(self):
        """Regression test: rapid-clicking Mine on multiple clips must serialize Numba/MLX transcription & deduplicate clicks."""
        import threading
        import time
        from unittest.mock import patch
        import cc_roughcut as rc

        # 1. Verify rc.transcribe_chunks never allows concurrent inner calls (protects Numba workqueue from SIGABRT)
        active = 0
        max_active = 0
        guard = threading.Lock()

        def _fake_locked(audio_info, chunks, model_size="small", initial_prompt="", progress_cb=None):
            nonlocal active, max_active
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.06)
            with guard:
                active -= 1
            return chunks, "mock-mlx"

        with patch.object(rc, "_transcribe_chunks_locked", side_effect=_fake_locked):
            threads = [
                threading.Thread(target=rc.transcribe_chunks, args=({"raw": [], "sr": 16000}, []))
                for _ in range(4)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5.0)
        self.assertEqual(max_active, 1)

        # 2. Verify start_mine_shorts_task deduplicates identical targets and serializes distinct clips cleanly
        m_active = 0
        m_max = 0

        def _fake_mine(clip_id, count=2, use_llm=True):
            nonlocal m_active, m_max
            with guard:
                m_active += 1
                m_max = max(m_max, m_active)
            time.sleep(0.08)
            with guard:
                m_active -= 1
            return {"count": 1, "engine": "mock", "jobs": []}

        self.shorts._MINE_TASKS.clear()
        with patch.object(self.shorts, "mine_shorts_from_clip", side_effect=_fake_mine):
            t1 = self.shorts.start_mine_shorts_task("clip", "clip_a", count=2, use_llm=False)
            t1_dup = self.shorts.start_mine_shorts_task("clip", "clip_a", count=2, use_llm=False)
            t2 = self.shorts.start_mine_shorts_task("clip", "clip_b", count=2, use_llm=False)
            t3 = self.shorts.start_mine_shorts_task("clip", "clip_c", count=2, use_llm=False)
            self.assertEqual(t1["task_id"], t1_dup["task_id"])
            self.assertNotEqual(t1["task_id"], t2["task_id"])
            self.assertIn("Queued", t2["message"])

            deadline = time.time() + 5.0
            while time.time() < deadline:
                statuses = [
                    (self.shorts.get_mine_shorts_task(tid) or {}).get("status")
                    for tid in (t1["task_id"], t2["task_id"], t3["task_id"])
                ]
                if all(s == "done" for s in statuses):
                    break
                time.sleep(0.03)
            self.assertEqual(statuses, ["done", "done", "done"])
        self.assertEqual(m_max, 1)

        # 3. Verify malformed LLM output (empty/bad segments) NEVER yields 0 Shorts — falls back cleanly to heuristic!
        units = [
            {"uid": 0, "start": 0.0, "end": 12.0, "text": "Tesla just posted $25 billion in energy revenue.", "keep": True},
            {"uid": 1, "start": 12.0, "end": 28.0, "text": "Margins expanded 30% while bears called for a crash.", "keep": True},
            {"uid": 2, "start": 28.0, "end": 44.0, "text": "Here is why TSLA is still mispriced for 2027.", "keep": True},
        ]
        with patch.object(self.shorts, "_call_short_miner_llm", return_value=({"shorts": [{"title": "Broken", "segments": []}]}, "MockBrokenLLM")):
            res = self.shorts.mine_shorts_from_units(
                source_kind="clip",
                source_id="clip_fallback",
                source_video="/tmp/fake.mp4",
                units=units,
                all_words=[],
                ticker="TSLA",
                topic="Tesla Energy",
                count=1,
                use_llm=True,
            )
        self.assertGreaterEqual(res["count"], 1)
        self.assertIn("heuristic-fallback", res["engine"])

    def test_narrative_architect_sentence_snapping_dedup_and_cold_open_tightening(self):
        """Regression test for Narrative Architect V2: complete sentences, zero overlapping clones, Whisper artifact stripping & cold-open order."""
        from unittest.mock import patch
        import cc_shorts_director as sdir

        # 1. Whisper hallucination stripping + decimal-safe sentence units (never splits "$3.5" or cuts mid-sentence)
        raw_words = [
            {"word": "Elon", "start": 10.0, "end": 10.4},
            {"word": "valued", "start": 10.5, "end": 10.9},
            {"word": "it", "start": 11.0, "end": 11.2},
            {"word": "at", "start": 11.3, "end": 11.5},
            {"word": "$3.", "start": 11.6, "end": 11.9},
            {"word": "5", "start": 11.95, "end": 12.2},
            {"word": "trillion.", "start": 12.3, "end": 12.9},
            {"word": "Thanks", "start": 13.4, "end": 13.7},
            {"word": "for", "start": 13.75, "end": 13.95},
            {"word": "watching!", "start": 14.0, "end": 14.5},
            {"word": "Both", "start": 15.0, "end": 15.3},
            {"word": "companies", "start": 15.4, "end": 16.0},
            {"word": "remain", "start": 16.1, "end": 16.5},
            {"word": "focused", "start": 16.6, "end": 17.1},
            {"word": "on", "start": 17.2, "end": 17.4},
            {"word": "their", "start": 17.5, "end": 17.8},
            {"word": "core", "start": 17.9, "end": 18.3},
            {"word": "mission.", "start": 18.4, "end": 19.0},
        ]
        units = self.shorts._words_to_sentence_units(raw_words)
        self.assertEqual(len(units), 2)
        self.assertIn("$3. 5 trillion.", units[0]["text"])
        self.assertNotIn("Thanks for watching", " ".join(u["text"] for u in units))
        self.assertTrue(units[1]["text"].endswith("core mission."))

        # 2. Float timestamp ending mid-sentence (17.8s on "their") MUST snap forward to complete sentence end (19.0s+)
        snapped = self.shorts._extract_raw_segments(
            {"segments": [{"start": 10.2, "end": 17.8, "role": "story"}]},
            units=units,
        )
        self.assertEqual(len(snapped), 1)
        self.assertLessEqual(snapped[0]["start"], 10.0)
        self.assertGreaterEqual(snapped[0]["end"], 19.0)

        # 3. Exact unit_ranges resolution + strict zero-overlap deduplication
        story_units = [
            {"uid": i, "start": i * 8.0, "end": i * 8.0 + 7.5, "text": f"Complete sentence number {i} about Tesla.", "keep": True}
            for i in range(12)
        ]
        fake_llm = {
            "shorts": [
                {"title": "Short A", "ticker": "TSLA", "recommended_layout": "presenter_cutout", "unit_ranges": [{"start_id": 0, "end_id": 6, "act": "story"}]},
                # Overlapping clone of Short A (units 1..7) -> MUST be rejected!
                {"title": "Short A Duplicate", "ticker": "TSLA", "recommended_layout": "presenter_cutout", "unit_ranges": [{"start_id": 1, "end_id": 7, "act": "story"}]},
            ]
        }
        with patch.object(self.shorts, "_call_short_miner_llm", return_value=(fake_llm, "MockGemini")):
            mres = self.shorts.mine_shorts_from_units(
                source_kind="clip",
                source_id="clip_dedup",
                source_video="/tmp/fake.mp4",
                units=story_units,
                all_words=[],
                ticker="TSLA",
                topic="TSLA",
                count=3,
                use_llm=True,
            )
        self.assertEqual(mres["count"], 1)
        self.assertEqual(mres["jobs"][0]["title"], "Short A")

        # 4. Cold-open segment order preservation during tightening + hallucination stripping
        cold_words = [
            {"word": "Setup", "start": 20.0, "end": 20.5},
            {"word": "body.", "start": 20.6, "end": 21.1},
            {"word": "Thanks", "start": 21.5, "end": 21.8},
            {"word": "for", "start": 21.85, "end": 22.0},
            {"word": "watching!", "start": 22.05, "end": 22.4},
            {"word": "Shocking", "start": 80.0, "end": 80.5},
            {"word": "hook!", "start": 80.6, "end": 81.1},
        ]
        ti = sdir.tighten_short_words_and_spans(
            cold_words,
            [{"start": 80.0, "end": 81.2, "role": "hook"}, {"start": 20.0, "end": 22.5, "role": "body"}],
        )
        kept_words = [w["word"] for w in ti["tight_words"]]
        self.assertEqual(kept_words[0], "Shocking")
        self.assertEqual(kept_words[-1], "body.")
        self.assertNotIn("Thanks", kept_words)

        # 5. Clamped sentence boundary NEVER bleeds into the next sentence's first word ("trillion." -> "I think")
        tight_units = [
            {"uid": 0, "start": 90.0, "end": 100.0, "text": "SpaceX is $1.8 trillion.", "keep": True},
            {"uid": 1, "start": 100.04, "end": 102.0, "text": "I think later it changes.", "keep": True},
        ]
        clamped = self.shorts._extract_raw_segments({"unit_ranges": [{"start_id": 0, "end_id": 0}]}, units=tight_units)
        self.assertLess(clamped[0]["end"], 100.04)
        bleed_words = [
            {"word": "trillion.", "start": 99.5, "end": 100.0},
            {"word": "I", "start": 100.04, "end": 100.12},
            {"word": "think", "start": 100.13, "end": 100.35},
        ]
        remapped = self.shorts.remap_words_for_segments(bleed_words, clamped)
        self.assertEqual([w["word"] for w in remapped], ["trillion."])

    def test_story_editor_v3_pronoun_guard_filler_trim_and_complete_arc(self):
        """Regression test for Story Editor V3: lowercase-period merge, leading filler trim, pronoun guard, and 55-75s complete arc."""
        from unittest.mock import patch

        # 1. Spurious WhisperX lowercase period ("entity. would be") MUST NOT split a sentence; collapsed <0.12s glitch dropped
        v2_words = [
            {"word": "The", "start": 0.0, "end": 0.2},
            {"word": "combined", "start": 0.25, "end": 0.7},
            {"word": "entity.", "start": 0.75, "end": 1.1},
            {"word": "would", "start": 1.15, "end": 1.4},
            {"word": "be", "start": 1.45, "end": 1.6},
            {"word": "worth", "start": 1.65, "end": 1.9},
            {"word": "trillions.", "start": 1.95, "end": 2.6},
            # Collapsed <0.12s alignment glitch (4 words in 0.05s) -> must be dropped!
            {"word": "and", "start": 4.90, "end": 4.91},
            {"word": "twenty", "start": 4.91, "end": 4.92},
            {"word": "six", "start": 4.92, "end": 4.93},
            {"word": "percent", "start": 4.93, "end": 4.95},
            {"word": "SpaceX", "start": 7.0, "end": 7.5},
            {"word": "and", "start": 7.55, "end": 7.7},
            {"word": "Tesla.", "start": 7.75, "end": 8.2},
            {"word": "Their", "start": 8.5, "end": 8.8},
            {"word": "merger", "start": 8.85, "end": 9.2},
            {"word": "talks", "start": 9.25, "end": 9.6},
            {"word": "collapsed.", "start": 9.65, "end": 10.3},
        ]
        v2_units = self.shorts._words_to_sentence_units(v2_words)
        self.assertEqual(len(v2_units), 3)
        self.assertIn("entity. would be worth trillions.", v2_units[0]["text"])
        self.assertNotIn("twenty six", " ".join(u["text"] for u in v2_units))

        # 2. Pronoun guard: opening on "Their merger talks collapsed." auto-prepends "SpaceX and Tesla."
        segs = self.shorts._extract_raw_segments({"hook_ids": [2], "body_ids": []}, units=v2_units, all_words=v2_words)
        self.assertEqual(len(segs), 1)
        self.assertLessEqual(segs[0]["start"], 7.0)
        self.assertGreaterEqual(segs[0]["end"], 10.3)

        # 3. Leading filler trim strips "So" off t=0.0s cleanly
        filler_words = [
            {"word": "So", "start": 10.0, "end": 10.3},
            {"word": "Nvidia", "start": 10.4, "end": 10.9},
            {"word": "announced", "start": 11.0, "end": 11.5},
            {"word": "a", "start": 11.55, "end": 11.65},
            {"word": "new", "start": 11.7, "end": 12.0},
            {"word": "framework.", "start": 12.05, "end": 12.8},
        ]
        trimmed_seg, trimmed_txt = self.shorts._trim_leading_filler_start({"start": 9.95, "end": 12.9, "role": "story"}, filler_words)
        self.assertEqual(trimmed_txt, "So")
        self.assertGreaterEqual(trimmed_seg["start"], 10.35)

        # 4. 2-Pass Story Editor V3 preserves complete 62s arc (>60s OK for Resolve trim; never starved to 35s!)
        long_units = [
            {"uid": i, "start": i * 8.0, "end": i * 8.0 + 7.6, "text": f"Nvidia thesis sentence number {i} explains full AI ownership.", "keep": True}
            for i in range(10)
        ]
        p1_resp = {"shorts": [{"title": "Draft", "ticker": "NVDA", "hook_ids": [0], "body_ids": [1, 2, 3]}]}
        p2_resp = {"doctor_fixes": ["Expanded to complete 64s arc"], "shorts": [{"title": "Will Nvidia Stop Selling GPUs?", "ticker": "NVDA", "hook_ids": [0], "body_ids": [1, 2, 3, 4, 5, 6, 7]}]}
        with patch.object(self.shorts, "_call_short_miner_llm", side_effect=[(p1_resp, "gemini-3.5-flash"), (p2_resp, "gemini-3.5-flash")]):
            res = self.shorts.mine_shorts_from_units(
                source_kind="roughcut",
                source_id="rc_v3_test",
                source_video="/tmp/fake.mp4",
                units=long_units,
                all_words=[],
                ticker="NVDA",
                topic="NVDA Ownership Framework",
                count=2,
                use_llm=True,
            )
        self.assertEqual(res["count"], 1)
        self.assertIn("2-Pass Producer V4", res["engine"])
        self.assertGreaterEqual(res["jobs"][0]["spec"]["duration_est_sec"], 60.0)

        # 5. Dynamic script-driven Auto count scales ceiling naturally with source length (0/None = Auto)
        self.assertEqual(self.shorts._compute_dynamic_short_ceiling(150.0, 0), (1, True))
        self.assertEqual(self.shorts._compute_dynamic_short_ceiling(300.0, 0), (2, True))
        self.assertEqual(self.shorts._compute_dynamic_short_ceiling(720.0, None), (4, True))
        self.assertEqual(self.shorts._compute_dynamic_short_ceiling(14400.0, 0), (12, True))
        self.assertEqual(self.shorts._compute_dynamic_short_ceiling(720.0, 3), (3, False))

        # 6. Lifecycle stage triage (active -> scheduled -> posted -> archived) & API filter
        j = self.shorts.create_short_job(source_kind="clip", source_id="life_1", ticker="NVDA", title="Lifecycle Test")
        self.assertEqual(j["lifecycle_stage"], "active")
        r_upd = self.client.put(f"/api/shorts/jobs/{j['id']}", json={"lifecycle_stage": "scheduled"})
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.get_json()["job"]["lifecycle_stage"], "scheduled")
        r_act = self.client.get("/api/shorts/jobs?lifecycle_stage=active").get_json()["jobs"]
        r_sch = self.client.get("/api/shorts/jobs?lifecycle_stage=scheduled").get_json()["jobs"]
        self.assertFalse(any(x["id"] == j["id"] for x in r_act))
        self.assertTrue(any(x["id"] == j["id"] for x in r_sch))
        stage = lambda **ticks: self.client.put(f"/api/shorts/jobs/{j['id']}", json=ticks).get_json()["job"]["lifecycle_stage"]
        self.assertEqual(stage(posted_yt=1), "posted")
        self.assertEqual(stage(posted_ig=1), "posted")
        self.assertEqual(stage(posted_yt=0), "posted")
        self.assertEqual(stage(posted_ig=0), "scheduled")  # no ticks left: approved, not posted
        self.assertEqual(stage(title="New name"), "scheduled")
        self.shorts.update_short_job(j["id"], lifecycle_stage="archived")
        self.assertEqual(self.shorts.get_short_job(j["id"])["lifecycle_stage"], "archived")

        # 7. Multi-chapter 2-hour livestream scan + 3-minute Short window (e.g. ~120s arc preserved intact)
        stream_units = [
            {
                "uid": i,
                "start": i * 10.0,
                "end": i * 10.0 + 9.5,
                "text": f"Livestream analysis point {i} covering NVDA margins and AI demand.",
                "keep": True,
            }
            for i in range(520)  # ~86 minutes => 3 overlapping 240-sentence chapters
        ]

        def _fake_chapter_llm(prompt, *args, **kwargs):
            if "SCRIPT DOCTOR" in prompt.upper() or "PASS 2" in prompt.upper():
                # Keep the 120s arc intact in Pass 2
                return (
                    {
                        "doctor_fixes": ["Preserved complete 2m arc under 3m limit"],
                        "shorts": [
                            {
                                "title": "Why Nvidia Data Center Demand Is Accelerating",
                                "ticker": "NVDA",
                                "hook_ids": [10],
                                "body_ids": list(range(11, 23)),
                            },
                            {
                                "title": "Meta CapEx Guidance Breakdown",
                                "ticker": "META",
                                "hook_ids": [260],
                                "body_ids": list(range(261, 270)),
                            },
                        ],
                    },
                    "gemini-3.5-flash",
                )
            # Pass 1 chapter responses (pick IDs present in that chapter)
            if "[S10]" in prompt:
                return (
                    {"shorts": [{"title": "NVDA Deep Dive", "ticker": "NVDA", "hook_ids": [10], "body_ids": list(range(11, 23))}]},
                    "gemini-3.5-flash",
                )
            if "[S260]" in prompt:
                return (
                    {"shorts": [{"title": "META CapEx", "ticker": "META", "hook_ids": [260], "body_ids": list(range(261, 270))}]},
                    "gemini-3.5-flash",
                )
            return ({"shorts": []}, "gemini-3.5-flash")

        progress_msgs = []
        with patch.object(self.shorts, "_call_short_miner_llm", side_effect=_fake_chapter_llm):
            sres = self.shorts.mine_shorts_from_units(
                source_kind="edited_video",
                source_id="stream_2hr_test",
                source_video="/tmp/fake_2hr_stream.mp4",
                units=stream_units,
                all_words=[],
                ticker="",
                topic="Power Hour Livestream",
                count=0,
                use_llm=True,
                progress_cb=lambda m: progress_msgs.append(m),
            )
        self.assertEqual(sres["count"], 2)
        durs = sorted([j["spec"]["duration_est_sec"] for j in sres["jobs"]])
        self.assertGreaterEqual(durs[-1], 115.0)
        self.assertLessEqual(durs[-1], 175.0)
        self.assertTrue(any("chapter" in m.lower() or "script doctor" in m.lower() for m in progress_msgs))

        # 8. Async /api/shorts/mine/video -> /api/shorts/mine-tasks/<tid> JSON serialization (never PosixPath 500)
        with tempfile.TemporaryDirectory() as td_raw:
            fake_vid = Path(td_raw) / "raw_stream_test.mp4"
            fake_vid.write_bytes(b"\x00" * 64)
            with patch.object(self.shorts, "mine_shorts_from_video_file", return_value={"ok": True, "count": 0, "jobs": []}):
                r_start = self.client.post(
                    "/api/shorts/mine/video",
                    json={"video_path": str(fake_vid), "count": 0, "use_llm": False, "async": True},
                )
                self.assertEqual(r_start.status_code, 200)
                tid = r_start.get_json()["task_id"]
                r_poll = self.client.get(f"/api/shorts/mine-tasks/{tid}")
                self.assertEqual(r_poll.status_code, 200)
                self.assertIsInstance(r_poll.get_json().get("target_id"), str)

        # 9. Multi-segment stitch must preserve real non-silent audio across all segments (regression for -91 dB silence bug)
        import re
        import cc_short_video as sv

        with tempfile.TemporaryDirectory() as td_aud:
            src_tone = Path(td_aud) / "tone_src.mp4"
            stitched_out = Path(td_aud) / "stitched_out.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#112233:s=320x180:r=30:d=5",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    str(src_tone),
                ],
                check=True,
            )
            out_p, dur_s, out_info = sv._extract_stitched_source(
                src_tone,
                [{"start": 0.5, "end": 1.8}, {"start": 3.0, "end": 4.2}],
                stitched_out,
            )
            self.assertTrue(out_info.get("has_audio"))
            self.assertGreaterEqual(dur_s, 2.3)
            vol_proc = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", str(out_p), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
            )
            m_mean = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", vol_proc.stderr)
            self.assertIsNotNone(m_mean, f"volumedetect missing: {vol_proc.stderr[:200]}")
            self.assertGreater(float(m_mean.group(1)), -25.0)

            # 10. Multi-layout still frame previewer (3 frames x 4 layouts + Flask image serving)
            pj = self.shorts.create_short_job(
                source_kind="clip",
                source_id="preview_test",
                ticker="NVDA",
                title="Layout Preview Test",
                spec={
                    "source_video": str(src_tone),
                    "segments": [{"start": 0.2, "end": 4.5, "role": "story"}],
                    "words": [{"word": "Nvidia", "start": 0.4, "end": 0.8}, {"word": "demand", "start": 0.9, "end": 1.3}],
                    "beats": [{"id": "b1", "kind": "motion", "template": "short_stat_punch", "start": 0.0, "end": 4.0, "props": {"headline": "$118B"}}],
                },
            )
            r_gen = self.client.post(
                f"/api/shorts/jobs/{pj['id']}/layout-previews",
                json={"use_remotion": False, "include_dual_host": True, "async": False},
            )
            self.assertEqual(r_gen.status_code, 200)
            gdata = r_gen.get_json()
            self.assertTrue(gdata["ok"])
            self.assertEqual(len(gdata["moments"]), 3)
            for lay in ("presenter_cutout", "split_media_top", "full_bleed_cutaway", "floating_card", "dual_host_stack"):
                self.assertIn(lay, gdata["previews"])
                self.assertEqual(len(gdata["previews"][lay]), 3)
            # Cached GET returns immediately & preview image serves valid 540x960 JPEG
            r_get = self.client.get(f"/api/shorts/jobs/{pj['id']}/layout-previews")
            self.assertEqual(r_get.status_code, 200)
            self.assertTrue(r_get.get_json()["cached"])
            img_url = gdata["previews"]["presenter_cutout"][0]["url"]
            r_jpg = self.client.get(img_url)
            self.assertEqual(r_jpg.status_code, 200)
            self.assertGreater(len(r_jpg.data), 2_000)
            r_jpg.close()

            # 11. Studio Color Grade defaults to Look 1 across long-form & Shorts, and new Shorts default to clean_bold captions
            import cc_color as color_eng

            self.assertEqual(color_eng.DEFAULT_COLOR_LOOK, "look1")
            self.assertEqual(sres["jobs"][0]["spec"].get("color_look"), "look1")
            self.assertEqual(sres["jobs"][0]["spec"].get("caption_style"), "clean_bold")

            # 12. Finance Whisper Glossary preserves 20ms timestamps while fixing EnScale/Navius/Core Weave/Cap Ex
            import cc_glossary as glossary

            raw_words = [
                {"word": "EnScale", "start": 1.0, "end": 1.4},
                {"word": "and", "start": 1.45, "end": 1.6},
                {"word": "Core", "start": 1.65, "end": 1.9},
                {"word": "Weave", "start": 1.92, "end": 2.25},
                {"word": "boost", "start": 2.3, "end": 2.6},
                {"word": "Navius's", "start": 2.65, "end": 3.05},
                {"word": "cap", "start": 3.1, "end": 3.3},
                {"word": "ex.", "start": 3.32, "end": 3.55},
            ]
            fixed_w, n_fix = glossary.apply_glossary_to_words(raw_words)
            self.assertGreaterEqual(n_fix, 4)
            self.assertEqual([w["word"] for w in fixed_w], ["Nscale", "and", "CoreWeave", "boost", "Nebius's", "CapEx."])
            self.assertEqual(fixed_w[2]["start"], 1.65)
            self.assertEqual(fixed_w[2]["end"], 2.25)

            # 13. New Shorts Remotion templates registered + Text Behind Head preview renders cleanly
            for ntpl in ("short_text_behind_head", "short_slider_reveal", "short_metric_counter", "short_verdict_stamp", "short_drawdown_chart"):
                self.assertIn(ntpl, sv.VALID_SHORT_TEMPLATES)
            r_gl = self.client.get("/api/glossary")
            self.assertEqual(r_gl.status_code, 200)
            self.assertGreater(len(r_gl.get_json()["entries"]), 20)

            # 14. Shorts >= 95s (up to 3 min / 180s) must never be truncated by legacy 95s Remotion/caption caps
            root_tsx = (Path(__file__).resolve().parents[1] / "motion_engine" / "src" / "Root.tsx").read_text(encoding="utf-8")
            sv_py = (Path(__file__).resolve().parents[1] / "cc_short_video.py").read_text(encoding="utf-8")
            self.assertIn("Math.min(210.0", root_tsx)
            self.assertIn("min(210.0,", sv_py)
            self.assertIn("overlay=0:'{cap_expr}':eof_action=pass", sv_py)

            # 15. Text Behind Head auto-aligns to presenter hairline (~22% subtle overlap, >=75% readable above hair)
            import numpy as _np

            fg_mask = _np.zeros((1920, 1080), dtype=_np.uint8)
            fg_mask[300:1920, 260:820] = 255
            txt_mask = _np.zeros((1920, 1080), dtype=_np.uint8)
            txt_mask[280:460, 100:980] = 255  # 180px tall headline starting too low
            head_y = sv._detect_head_top_y_from_alpha(fg_mask)
            self.assertEqual(head_y, 300)
            dy = sv._compute_tbh_head_offset_y(head_y, txt_mask, 1920, overlap_ratio=0.22)
            # Final text bottom (460 + dy) should tuck only ~40px behind head_y=300 (never covering >30% of text!)
            final_bot = 460 + dy
            final_top = 280 + dy
            self.assertGreaterEqual(final_top, 65)
            self.assertGreaterEqual(final_bot, 320)
            self.assertLessEqual(final_bot, 355)

            # 16. Zero-tradeoff Shorts re-render speedups: cache-first Remotion (0s), persistent bundle fingerprint, TBH trim + single-pass composite
            import cc_motion as _mot
            eng_dir = _mot.find_motion_engine_dir()
            if eng_dir:
                fp1 = sv._short_remotion_src_fingerprint(eng_dir)
                fp2 = sv._short_remotion_src_fingerprint(eng_dir)
                self.assertEqual(len(fp1), 16)
                self.assertEqual(fp1, fp2)
            self.assertNotIn("base_with_tbh.mp4", sv_py)
            self.assertIn("tbh_src_trim_", sv_py)
            self.assertIn("base_presenter_", sv_py)
            self.assertIn("_get_cached_short_remotion_bundle", sv_py)

            # 17. Split financial numbers, currency signs, decimals & percentages stay atomic across caption lines
            split_num_words = [
                {"word": "EPS", "start": 0.0, "end": 0.2},
                {"word": "$1.", "start": 0.25, "end": 0.45},
                {"word": ".53", "start": 0.48, "end": 0.72},
                {"word": "up", "start": 0.8, "end": 0.95},
                {"word": "13", "start": 1.0, "end": 1.15},
                {"word": ".", "start": 1.16, "end": 1.19},
                {"word": "6", "start": 1.2, "end": 1.32},
                {"word": "%", "start": 1.33, "end": 1.45},
                {"word": "with", "start": 1.5, "end": 1.65},
                {"word": "$", "start": 1.7, "end": 1.78},
                {"word": "118", "start": 1.8, "end": 2.0},
                {"word": "B", "start": 2.02, "end": 2.15},
                {"word": "in", "start": 2.2, "end": 2.3},
                {"word": "2026.", "start": 2.35, "end": 2.65},
                {"word": "Here", "start": 2.75, "end": 2.95},
            ]
            merged_nums, n_num_fixes = glossary.merge_split_financial_tokens(split_num_words)
            self.assertGreaterEqual(n_num_fixes, 5)
            self.assertEqual(
                [w["word"] for w in merged_nums],
                ["EPS", "$1.53", "up", "13.6%", "with", "$118B", "in", "2026.", "Here"],
            )
            self.assertEqual(merged_nums[1]["start"], 0.25)
            self.assertEqual(merged_nums[1]["end"], 0.72)
            # SRT export must never break "$1.53" or "13.6%" across cue lines
            import cc_shorts as _sh
            srt_test = Path(self._tmp.name) / "num_captions.srt"
            _sh.export_short_srt(split_num_words, srt_test)
            srt_txt = srt_test.read_text(encoding="utf-8")
            self.assertIn("$1.53", srt_txt)
            self.assertIn("13.6%", srt_txt)
            self.assertIn("$118B", srt_txt)
            self.assertNotIn("$1.\n", srt_txt)

    def test_shorts_producer_v4_opinion_take_kill_gate_and_topic_purity(self):
        """Regression test for Shorts Producer V4: glossary pre-clean, topic-pure completion, Pass 2 kill gate & scorecard."""
        from unittest.mock import patch

        # 1. Pre-mine glossary cleanup fixes real Whisper livestream mishearings ("SOFA", "Nevis", "tank queue")
        raw_words = [
            {"word": "SOFA", "start": 0.0, "end": 0.4},
            {"word": "and", "start": 0.45, "end": 0.6},
            {"word": "Nevis", "start": 0.65, "end": 1.0},
            {"word": "filed", "start": 1.05, "end": 1.3},
            {"word": "their", "start": 1.35, "end": 1.5},
            {"word": "tank", "start": 1.55, "end": 1.8},
            {"word": "queue.", "start": 1.85, "end": 2.1},
        ]
        cleaned_words = self.shorts._clean_words_for_mining(raw_words)
        joined_clean = " ".join(w["word"] for w in cleaned_words)
        self.assertIn("SoFi", joined_clean)
        self.assertIn("Nebius", joined_clean)
        self.assertIn("10-Q", joined_clean)

        # 2. Topic-pure extension NEVER bleeds a finished 42s SoFi answer into an adjacent APLD/Nvidia chat Q&A
        mixed_units = [
            {"uid": 0, "start": 0.0, "end": 22.0, "text": "Affirm is moving into banking, how much of a headwind is that for SoFi? I do not think it is a headwind at all.", "keep": True},
            {"uid": 1, "start": 22.4, "end": 42.0, "text": "SoFi spent years scaling eight products around SoFi Plus and competitors will take years to match that ecosystem.", "keep": True},
            {"uid": 2, "start": 42.5, "end": 55.0, "text": "Should we buy more APLD right now because Nvidia data centers are down?", "keep": True},
            {"uid": 3, "start": 55.5, "end": 70.0, "text": "Google and Meta breakup fears always hit big tech.", "keep": True},
        ]
        segs_stop = self.shorts._extend_short_segments_to_target(
            [{"start": 0.0, "end": 42.0, "role": "story"}],
            mixed_units,
            occupied_spans=[],
            min_raw_sec=48.0,
        )
        self.assertLessEqual(segs_stop[0]["end"], 42.2)

        # 3. Topic-pure extension DOES finish a cut-off 38s SoFi thought when the very next sentence continues SoFi's verdict
        cont_units = [
            {"uid": 0, "start": 0.0, "end": 20.0, "text": "SoFi trades at a compressed multiple even though revenue grew 35%.", "keep": True},
            {"uid": 1, "start": 20.4, "end": 38.0, "text": "Their SoFi Plus flywheel keeps customer acquisition costs falling.", "keep": True},
            {"uid": 2, "start": 38.5, "end": 49.0, "text": "Therefore I think SoFi gets re-rated significantly higher once institutions anticipate rate cuts.", "keep": True},
        ]
        segs_cont = self.shorts._extend_short_segments_to_target(
            [{"start": 0.0, "end": 38.0, "role": "story"}],
            cont_units,
            occupied_spans=[],
            min_raw_sec=48.0,
        )
        self.assertGreaterEqual(segs_cont[0]["end"], 48.8)

        # 4. Pass 2 Executive Producer kill gate drops low-score/killed takes, sorts by score desc, and populates literal opener/closer
        test_units = [
            {"uid": i, "start": i * 10.0, "end": i * 10.0 + 9.0, "text": f"Robinhood metric point {i} shows prediction markets replaced $148M crypto drop.", "keep": True}
            for i in range(22)
        ]
        test_words = []
        for u in test_units:
            t0 = u["start"]
            for wi, tok in enumerate(u["text"].split()):
                test_words.append({"word": tok, "start": round(t0 + wi * 0.4, 2), "end": round(t0 + wi * 0.4 + 0.35, 2)})

        p1 = {
            "editorial_decision": "Found 3 candidates",
            "shorts": [
                {"title": "Dry Fed News Readout", "ticker": "MARKET", "hook_ids": [0], "body_ids": [1, 2]},
                {"title": "HOOD Valuation Compression", "ticker": "HOOD", "hook_ids": [4], "body_ids": [5, 6, 7]},
                {"title": "HOOD $148M Crypto Replaced", "ticker": "HOOD", "hook_ids": [9], "body_ids": [10, 11, 12, 13]},
            ],
        }
        p2 = {
            "doctor_fixes": ["Killed dry Fed readout; ranked $148M prediction-market swap #1"],
            "killed": [{"title": "Dry Fed News Readout", "score": 48, "reason": "Pure news readout with zero opinion from Tevis"}],
            "shorts": [
                {
                    "title": "HOOD Valuation Compression",
                    "ticker": "HOOD",
                    "verdict": "keep",
                    "score": 81,
                    "score_breakdown": {"take_strength": 24, "catalyst_clarity": 16, "data_backing": 17, "topic_purity": 16, "hook_punch": 8},
                    "take_summary": "Multiple fell from 51x to 31x while estimates rose — risk is largely priced in.",
                    "hook_ids": [4],
                    "body_ids": [5, 6, 7],
                },
                {
                    "title": "HOOD $148M Crypto Replaced",
                    "ticker": "HOOD",
                    "verdict": "keep",
                    "score": 92,
                    "score_breakdown": {"take_strength": 28, "catalyst_clarity": 19, "data_backing": 19, "topic_purity": 18, "hook_punch": 8},
                    "take_summary": "Prediction markets replaced $148M in lost crypto revenue nearly dollar-for-dollar.",
                    "hook_ids": [9],
                    "body_ids": [10, 11, 12, 13],
                },
                {
                    "title": "Sneaky Weak Take",
                    "ticker": "HOOD",
                    "verdict": "keep",
                    "score": 65,  # Below 74 bar -> MUST be killed by Python gate!
                    "hook_ids": [0],
                    "body_ids": [1],
                },
            ],
        }
        p2_prompts_seen = []

        def _mock_v4_llm(prompt, *args, **kwargs):
            if "EXECUTIVE SHORTS PRODUCER" in prompt.upper():
                p2_prompts_seen.append(prompt)
                return p2, "Claude (Paid Sub CLI)"
            return p1, "Claude (Paid Sub CLI)"

        with patch.object(self.shorts, "_call_short_miner_llm", side_effect=_mock_v4_llm):
            res = self.shorts.mine_shorts_from_units(
                source_kind="roughcut",
                source_id="v4_gate_test",
                source_video="/tmp/fake.mp4",
                units=test_units,
                all_words=test_words,
                ticker="HOOD",
                topic="HOOD Breakdown",
                count=0,
                use_llm=True,
            )
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["killed_count"], 2)  # 1 explicit killed + 1 below-74 gate
        # Highest score (92) MUST be sorted first!
        self.assertEqual(res["jobs"][0]["title"], "HOOD $148M Crypto Replaced")
        self.assertEqual(res["jobs"][0]["spec"]["editorial_score"], 92)
        self.assertIn("Prediction markets", res["jobs"][0]["spec"]["take_summary"])
        self.assertTrue(res["jobs"][0]["spec"]["hook_line"].startswith("Robinhood metric point 9"))
        self.assertTrue(len(res["jobs"][0]["spec"]["closing_line"]) > 10)
        # Pass 2 prompt MUST include BEFORE/AFTER surgical context & literal first/last line
        self.assertTrue(p2_prompts_seen)
        self.assertIn("BEFORE CONTEXT", p2_prompts_seen[0])
        self.assertIn("AFTER CONTEXT", p2_prompts_seen[0])
        self.assertIn("LITERAL FIRST SPOKEN LINE", p2_prompts_seen[0])

        # 5. If Pass 2 kills ALL candidates, return 0 jobs cleanly (NEVER dump heuristic fallback junk!)
        p2_kill_all = {
            "doctor_fixes": ["Killed all weak banter candidates"],
            "killed": [{"title": "Dry Fed News Readout", "score": 44, "reason": "No opinion from Tevis"}],
            "shorts": [],
        }
        with patch.object(
            self.shorts,
            "_call_short_miner_llm",
            side_effect=[(p1, "Claude (Paid Sub CLI)"), (p2_kill_all, "Claude (Paid Sub CLI)")],
        ):
            res_zero = self.shorts.mine_shorts_from_units(
                source_kind="clip",
                source_id="v4_kill_all",
                source_video="/tmp/fake.mp4",
                units=test_units,
                all_words=test_words,
                ticker="HOOD",
                topic="Banter Stream",
                count=0,
                use_llm=True,
            )
        self.assertEqual(res_zero["count"], 0)
        self.assertGreaterEqual(res_zero["killed_count"], 1)
        self.assertNotIn("heuristic-fallback", res_zero["engine"])

    def test_descript_script_cut_editor_sentence_and_word_reclip(self):
        """Verify Descript-style Script Cut Editor: before/inside/after context, mid-cut restore & part-of-sentence word cuts."""
        import json
        from cc_db import with_db

        # Seed a parent Rough Cut with 5 sentences (S0 before, S1 kept, S2 cut in middle, S3 kept, S4 after)
        rc_sentences = [
            (0.0, "Intro housekeeping before the real thesis."),
            (5.0, "Robinhood lost $148M in crypto revenue this quarter."),
            (11.0, "Meanwhile prediction markets exploded $146M higher."),
            (17.0, "Honestly I think this swap makes Robinhood way stronger."),
            (23.0, "Thanks for watching subscribe below."),
        ]
        rc_units = []
        for idx, (t0, txt) in enumerate(rc_sentences):
            wlist = []
            cur_t = t0
            for tok in txt.split():
                wlist.append({"word": tok, "start": round(cur_t, 3), "end": round(cur_t + 0.35, 3)})
                cur_t += 0.42
            rc_units.append({
                "uid": idx,
                "start": wlist[0]["start"],
                "end": wlist[-1]["end"],
                "text": txt,
                "keep": True,
                "words": wlist,
            })

        rc_id = "rc_script_ed_1"
        with with_db() as conn:
            conn.execute(
                "INSERT INTO roughcut_jobs (id, video_path, analysis_json, status) VALUES (?, ?, ?, 'ready')",
                (rc_id, "/tmp/fake_rc.mp4", json.dumps({"units": rc_units})),
            )
            conn.commit()

        # Short initially keeps S1 (5.0..8.8) and S3 (17.0..21.2), skipping S0, S2 (middle!), and S4
        job = self.shorts.create_short_job(
            source_kind="roughcut",
            source_id=rc_id,
            ticker="HOOD",
            title="HOOD Swap",
            spec={
                "source_video": "/tmp/fake_rc.mp4",
                "segments": [
                    {"start": rc_units[1]["start"] - 0.05, "end": rc_units[1]["end"] + 0.1, "role": "story"},
                    {"start": rc_units[3]["start"] - 0.05, "end": rc_units[3]["end"] + 0.1, "role": "story"},
                ],
                "duration_est_sec": 8.0,
                "beats": [{"id": "b1", "start": 0.0, "end": 8.0, "kind": "motion", "template": "short_stat_punch", "props": {}}],
            },
        )
        sid = job["id"]

        # 1. GET /api/shorts/jobs/<sid>/script-editor shows before/inside/after + cut middle sentence S2
        r_get = self.client.get(f"/api/shorts/jobs/{sid}/script-editor?pad_before=5&pad_after=5")
        self.assertEqual(r_get.status_code, 200)
        ed = r_get.get_json()
        self.assertTrue(ed["ok"])
        self.assertTrue(ed["has_parent_context"])
        sents = ed["sentences"]
        # S4 ("Thanks for watching...") is stripped as Whisper hallucination or kept; verify S0..S3 regions & states!
        by_text = { " ".join(w["word"] for w in s["words"]): s for s in sents }
        s0 = [s for s in sents if "housekeeping" in " ".join(w["word"] for w in s["words"])][0]
        s1 = [s for s in sents if "$148M" in " ".join(w["word"] for w in s["words"])][0]
        s2 = [s for s in sents if "$146M" in " ".join(w["word"] for w in s["words"])][0]
        s3 = [s for s in sents if "stronger." in " ".join(w["word"] for w in s["words"])][0]
        self.assertEqual((s0["region"], s0["state"]), ("before", "cut"))
        self.assertEqual((s1["region"], s1["state"]), ("inside", "kept"))
        self.assertEqual((s2["region"], s2["state"]), ("inside", "cut"))
        self.assertEqual((s3["region"], s3["state"]), ("inside", "kept"))

        # 2. Restore S2 completely AND cut part of S3 ("Honestly") -> apply-script-cuts re-clips cleanly!
        kept_wids = (
            [w["wid"] for w in s1["words"]]
            + [w["wid"] for w in s2["words"]]
            + [w["wid"] for w in s3["words"] if w["word"] != "Honestly"]
        )
        r_apply = self.client.post(
            f"/api/shorts/jobs/{sid}/apply-script-cuts",
            json={"kept_wids": kept_wids, "also_rerender": False},
        )
        self.assertEqual(r_apply.status_code, 200)
        res = r_apply.get_json()
        self.assertTrue(res["ok"])
        new_words = [w["word"] for w in (res["job"]["spec"].get("words") or [])]
        self.assertIn("$146M", new_words)  # S2 restored!
        self.assertNotIn("Honestly", new_words)  # Part of S3 surgically removed!
        self.assertNotIn("housekeeping", new_words)  # S0 still cut!
        self.assertIn("stronger.", new_words)

        # 3. Reloading script-editor reflects S2=kept and S3=partial!
        r_get2 = self.client.get(f"/api/shorts/jobs/{sid}/script-editor?pad_before=5&pad_after=5")
        sents2 = r_get2.get_json()["sentences"]
        s2_after = [s for s in sents2 if "$146M" in " ".join(w["word"] for w in s["words"])][0]
        s3_after = [s for s in sents2 if "stronger." in " ".join(w["word"] for w in s["words"])][0]
        self.assertEqual(s2_after["state"], "kept")
        self.assertEqual(s3_after["state"], "partial")

    def test_shorts_intro_banner_non_overlap_and_context_first_opening(self):
        """Verify Shorts beat #1 never overlaps the opening Hook Banner/TBH AND mid-analysis openers pull preceding premise context."""
        import cc_short_video as sv
        import cc_shorts as sh
        import cc_shorts_director as sdir

        # 1. _enforce_intro_and_beat_non_overlap pushes Beat #1 cleanly past banner_dur (3.45s) with zero beat overlaps
        raw_beats = [
            {"id": "b1", "start": 0.0, "end": 6.0, "kind": "motion", "template": "short_stat_punch"},
            {"id": "b2", "start": 5.5, "end": 12.0, "kind": "motion", "template": "short_bars_compare"},
            {"id": "b3", "start": 12.0, "end": 18.0, "kind": "motion", "template": "short_verdict_stamp"},
        ]
        cleaned = sv._enforce_intro_and_beat_non_overlap(
            raw_beats,
            intro_hold_sec=3.45,
            total_dur=20.0,
            extend_final_to_end=True,
        )
        self.assertEqual(len(cleaned), 3)
        self.assertGreaterEqual(cleaned[0]["start"], 3.45, f"Beat 1 overlapped intro banner: {cleaned}")
        self.assertLessEqual(cleaned[0]["end"], cleaned[1]["start"], f"Beat 1 overlapped Beat 2: {cleaned}")
        self.assertEqual(cleaned[-1]["end"], 20.0)

        # Case 1b: Beat #1 completely inside the intro banner window gets cleanly shifted past hold when room exists
        short_b1 = [
            {"id": "b1", "start": 0.0, "end": 3.2, "kind": "motion", "template": "short_stat_punch"},
            {"id": "b2", "start": 9.0, "end": 16.0, "kind": "motion", "template": "short_bars_compare"},
        ]
        cleaned_b = sv._enforce_intro_and_beat_non_overlap(short_b1, intro_hold_sec=3.45, total_dur=18.0)
        self.assertEqual(len(cleaned_b), 2)
        self.assertEqual(cleaned_b[0]["start"], 3.45)
        self.assertLessEqual(cleaned_b[0]["end"], cleaned_b[1]["start"])

        # 2. Director resolve_directed_beats honors intro_hold_sec so Beat 1 never starts at 0.0s behind banner
        words = [
            {"word": "Nvidia", "start": 0.1, "end": 0.4},
            {"word": "gave", "start": 0.4, "end": 0.6},
            {"word": "Amazon", "start": 0.6, "end": 1.0},
            {"word": "receivables", "start": 4.2, "end": 4.8},
            {"word": "hit", "start": 4.8, "end": 5.0},
            {"word": "81B", "start": 5.0, "end": 5.4},
        ]
        directed = sdir.resolve_directed_beats(
            [
                {"trigger_phrase": "Nvidia gave Amazon", "start": 0.0, "duration_sec": 5.0, "template": "short_stat_punch", "props": {}},
                {"trigger_phrase": "receivables hit 81B", "start": 4.2, "duration_sec": 5.0, "template": "short_bars_compare", "props": {}},
            ],
            words=words,
            total_dur=15.0,
            fallback_ticker="NVDA",
            intro_hold_sec=3.45,
        )
        self.assertGreaterEqual(directed[0]["start"], 3.45, f"Directed beat 1 overlapped banner: {directed}")
        self.assertLessEqual(directed[0]["end"], directed[1]["start"])

        # 3. Context-first guard prepends the premise sentence when draft opens mid-analysis ("When you look at...")
        units = [
            {"start": 0.0, "end": 4.5, "text": "Nvidia gave Amazon a full year to pay their deal and Meta 90 days to pay back their deal.", "has_meta": False},
            {"start": 4.6, "end": 9.2, "text": "When you look at accounts receivable growing to $81 billion, here is why that matters.", "has_meta": False},
            {"start": 9.3, "end": 14.0, "text": "In my view this financing flexibility locks hyperscalers into CUDA for years.", "has_meta": False},
        ]
        h_ids, b_ids = sh._ensure_no_dangling_opener_pronoun([1], [2], units)
        self.assertEqual(h_ids, [0, 1], f"Expected premise sentence 0 prepended before mid-analysis opener: {h_ids}")
        self.assertEqual(b_ids, [2])

    def test_shorts_visual_qa_contact_sheet_and_reference_blueprint_analyzer(self):
        """Verify 9-frame Shorts Visual QA (deterministic audit + sheet + routes) & Reference Blueprint Analyzer."""
        import cc_shorts_qa as sqa
        import cc_shorts_director as sdir

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1. Build a clean 1080x1920 6s test video with bright non-blank pattern + 440Hz sine audio
            clean_mp4 = td_p / "clean_short.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-af", "volume=4.8dB",  # a clean Short is at the usual sound level too
                    "-c:a", "aac", "-b:a", "96k", str(clean_mp4),
                ],
                check=True,
            )

            # Verify contact sheet generation (3x3 grid PNG + 9 frame stats)
            sheet_p = td_p / "clean_sheet.png"
            sres = sqa.generate_9frame_contact_sheet(clean_mp4, sheet_p)
            self.assertTrue(sres["ok"])
            self.assertTrue(sheet_p.is_file())
            self.assertGreater(sheet_p.stat().st_size, 5_000)
            self.assertEqual(len(sres["timestamps"]), 9)
            self.assertEqual(len(sres["frame_stats"]), 9)

            # Verify clean Short passes deterministic Visual QA cleanly
            clean_spec = {
                "banner": {"headline": "NVIDIA $81B", "exitSec": 3.2},
                "beats": [{"id": "b1", "start": 3.4, "end": 6.0, "kind": "motion", "template": "short_stat_punch",
                           "props": {"prefix": "$", "statNumber": 81, "suffix": "B"}}],
                "caption_y": 1350,
                "words": [
                    {"word": "Nvidia", "start": 0.1, "end": 0.5},
                    {"word": "$81B", "start": 0.6, "end": 1.1},
                ],
            }
            qa_clean = sqa.run_short_visual_qa(clean_mp4, spec=clean_spec, work_dir=td_p / "qa_clean", use_vision=False)
            self.assertTrue(qa_clean["ok"])
            self.assertEqual(qa_clean["status"], "pass", f"Clean short should pass QA: {qa_clean}")
            self.assertTrue(qa_clean["audio_ok"])
            self.assertGreaterEqual(qa_clean["score"], 90)
            self.assertEqual(qa_clean["issues"], [])

            # 2. Build a broken 1080x1920 silent all-black video + defective spec -> catches every deterministic defect
            bad_mp4 = td_p / "bad_short.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30:d=5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    str(bad_mp4),
                ],
                check=True,
            )
            bad_spec = {
                "banner": {"headline": "OVERLAP TEST", "exitSec": 3.4},
                "beats": [{"id": "b1", "start": 0.0, "end": 4.5, "kind": "motion", "template": "short_stat_punch"}],
                "caption_y": 1700,
                "words": [{"word": "$", "start": 0.2, "end": 0.3}, {"word": "1.53", "start": 0.35, "end": 0.7}],
            }
            qa_bad = sqa.run_short_visual_qa(bad_mp4, spec=bad_spec, work_dir=td_p / "qa_bad", use_vision=False)
            self.assertTrue(qa_bad["ok"])
            self.assertEqual(qa_bad["status"], "fail")
            self.assertFalse(qa_bad["audio_ok"])
            cats = {i["category"] for i in qa_bad["issues"]}
            self.assertIn("audio", cats)
            self.assertIn("blank_frame", cats)
            self.assertIn("overlap", cats)
            self.assertIn("safe_zone", cats)
            self.assertIn("caption_break", cats)

            # 3. Verify Flask Visual QA routes on a rendered Short job
            job = self.shorts.create_short_job(
                source_kind="clip",
                source_id="qa_route_test",
                ticker="NVDA",
                title="QA Route Short",
                spec=clean_spec,
            )
            self.shorts.update_short_job(job["id"], status="done", output_mp4_path=str(clean_mp4))
            r_qa = self.client.post(f"/api/shorts/jobs/{job['id']}/visual-qa", json={"use_vision": False})
            self.assertEqual(r_qa.status_code, 200, r_qa.get_data(as_text=True))
            qa_body = r_qa.get_json()
            self.assertTrue(qa_body["ok"])
            self.assertEqual(qa_body["visual_qa"]["status"], "pass")
            r_img = self.client.get(f"/api/shorts/jobs/{job['id']}/visual-qa/sheet")
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.data[:8], b"\x89PNG\r\n\x1a\n")
            r_img.close()

            # 4. Reference Short Blueprint Analyzer (local MP4 with 2 hard scene cuts -> analyze -> activate -> director prompt -> delete)
            ref_mp4 = td_p / "ref_cuts.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#0A2540:s=360x640:r=30:d=2",
                    "-f", "lavfi", "-i", "color=c=#E3AD5B:s=360x640:r=30:d=2",
                    "-f", "lavfi", "-i", "color=c=#DC2626:s=360x640:r=30:d=2",
                    "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                    "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    str(ref_mp4),
                ],
                check=True,
            )
            orig_refs_dir = sqa.REFS_CACHE_DIR
            sqa.REFS_CACHE_DIR = td_p / "refs_cache"
            try:
                r_an = self.client.post(
                    "/api/shorts/references/analyze",
                    json={
                        "video_path": str(ref_mp4),
                        "title": "Fast-Cut Finance Reference",
                        "use_llm": False,
                        "transcribe": False,
                    },
                )
                self.assertEqual(r_an.status_code, 200, f"Analyze failed: {r_an.get_data(as_text=True)}")
                an_data = r_an.get_json()
                self.assertTrue(an_data["ok"])
                ref = an_data["reference"]
                ref_id = ref["id"]
                self.assertEqual(ref["title"], "Fast-Cut Finance Reference")
                self.assertTrue(ref["has_sheet"])
                self.assertGreaterEqual(ref["blueprint"]["cut_count"], 2)
                self.assertGreaterEqual(ref["blueprint"]["cuts_first_5s"], 2)

                # Sheet route serves valid PNG
                r_rsheet = self.client.get(f"/api/shorts/references/{ref_id}/sheet")
                self.assertEqual(r_rsheet.status_code, 200)
                self.assertEqual(r_rsheet.data[:8], b"\x89PNG\r\n\x1a\n")
                r_rsheet.close()

                # Activate blueprint -> Shorts Director prompt includes its pacing & title!
                r_act = self.client.post(f"/api/shorts/references/{ref_id}/activate", json={"active": True})
                self.assertEqual(r_act.status_code, 200)
                self.assertTrue(r_act.get_json()["reference"]["active"])

                r_list = self.client.get("/api/shorts/references").get_json()
                self.assertEqual(len(r_list["references"]), 1)
                self.assertTrue(r_list["references"][0]["active"])

                dir_prompt = sdir._build_shorts_director_prompt(
                    ticker="NVDA",
                    title="NVDA Receivables",
                    total_dur=45.0,
                    timed_transcript="[0.1s] Nvidia gave Amazon a full year to pay.",
                )
                self.assertIn("ACTIVE REFERENCE SHORT BLUEPRINT", dir_prompt)
                self.assertIn("Fast-Cut Finance Reference", dir_prompt)

                # Delete removes DB row and cached folder cleanly
                r_del = self.client.delete(f"/api/shorts/references/{ref_id}")
                self.assertEqual(r_del.status_code, 200)
                self.assertEqual(self.client.get("/api/shorts/references").get_json()["references"], [])
                self.assertFalse((sqa.REFS_CACHE_DIR / ref_id).exists())
            finally:
                sqa.REFS_CACHE_DIR = orig_refs_dir

    def test_import_edited_short_keep_cuts_vs_ai_tighten(self):
        """Regression test for POST /api/shorts/import-edited (hashlib/lock/align fix + Keep Exact Cuts vs AI Tighten)."""
        from unittest.mock import patch
        import cc_short_video as sv

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            edited_mp4 = td_p / "davinci_edited_short.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#0A2540:s=1920x1080:r=30:d=8",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=8",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", str(edited_mp4),
                ],
                check=True,
            )

            # Fake aligned transcript with a long 2.5s dead pause + finance term ("Navius") so both modes are tested cleanly
            fake_words = [
                {"word": "Navius", "start": 0.2, "end": 0.7},
                {"word": "grew", "start": 0.75, "end": 1.1},
                {"word": "revenue", "start": 1.15, "end": 1.65},
                {"word": "100%.", "start": 1.7, "end": 2.1},
                # 2.5s dead pause from 2.1 -> 4.6
                {"word": "Um", "start": 4.6, "end": 4.85},
                {"word": "this", "start": 4.9, "end": 5.2},
                {"word": "is", "start": 5.25, "end": 5.45},
                {"word": "huge.", "start": 5.5, "end": 6.1},
            ]

            with patch.object(sv, "align_short_transcript", return_value=(fake_words, "mock-20ms")):
                # 1. Default mode: Keep My Exact Cuts (allow_ai_cuts=False, auto_render=False)
                r_keep = self.client.post(
                    "/api/shorts/import-edited",
                    json={
                        "video_path": str(edited_mp4),
                        "ticker": "NBIS",
                        "title": "Nebius Edited Cut",
                        "layout": "full_bleed_cutaway",
                        "matting_mode": "chromakey",
                        "allow_ai_cuts": False,
                        "auto_direct": True,
                        "auto_render": False,
                        "use_llm": False,
                        "async": False,
                    },
                )
                self.assertEqual(r_keep.status_code, 200, r_keep.get_data(as_text=True))
                d_keep = r_keep.get_json()
                self.assertTrue(d_keep["ok"])
                self.assertFalse(d_keep["allow_ai_cuts"])
                j_keep = d_keep["job"]
                self.assertEqual(j_keep["layout"], "full_bleed_cutaway")
                self.assertEqual(j_keep["matting_mode"], "chromakey")
                # Exact full cut preserved: 1 segment [0.0, ~8.0], zero cuts, finance glossary applied ("Nebius")
                segs_keep = j_keep["spec"]["segments"]
                self.assertEqual(len(segs_keep), 1)
                self.assertEqual(segs_keep[0]["start"], 0.0)
                self.assertGreaterEqual(segs_keep[0]["end"], 7.9)
                self.assertFalse(j_keep["spec"]["tightened_mode"])
                self.assertTrue(j_keep["spec"]["keep_full_cut"])
                self.assertEqual(j_keep["spec"]["words"][0]["word"], "Nebius")
                self.assertGreaterEqual(len(j_keep["spec"].get("beats") or []), 1)

                # 2. Optional mode: Let AI Producer Tighten & Trim Further (allow_ai_cuts=True)
                r_ai = self.client.post(
                    "/api/shorts/import-edited",
                    json={
                        "video_path": str(edited_mp4),
                        "ticker": "NBIS",
                        "title": "Nebius AI Tightened",
                        "layout": "presenter_cutout",
                        "allow_ai_cuts": True,
                        "auto_direct": True,
                        "auto_render": False,
                        "use_llm": False,
                        "async": False,
                    },
                )
                self.assertEqual(r_ai.status_code, 200, r_ai.get_data(as_text=True))
                d_ai = r_ai.get_json()
                self.assertTrue(d_ai["ok"])
                self.assertTrue(d_ai["allow_ai_cuts"])
                j_ai = d_ai["job"]
                self.assertTrue(j_ai["spec"]["tightened_mode"])
                self.assertLess(j_ai["spec"]["duration_est_sec"], 7.5)
                # Original uncut segment still preserved for non-destructive toggle back!
                self.assertEqual(len(j_ai["spec"]["original_segments"]), 1)
                self.assertGreaterEqual(j_ai["spec"]["original_segments"][0]["end"], 7.9)


if __name__ == "__main__":
    unittest.main()
