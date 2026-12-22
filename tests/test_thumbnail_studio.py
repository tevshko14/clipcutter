"""Automated QA unit & Flask API tests for ClipCutter AI Thumbnail Studio."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class TestThumbnailStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_home = Path(cls._tmp.name)
        cls._orig_home = os.environ.get("HOME")
        os.environ["HOME"] = str(tmp_home)

        import cc_config
        import cc_db
        import cc_thumbnail_studio as ts

        cls.cfg = cc_config
        cls.db = cc_db
        cls.ts = ts

        # Snapshot original paths so unittest discover never touches ~/.clipcutter
        cls._orig_paths = {
            "cfg_app_dir": cc_config.APP_DIR,
            "cfg_config_path": cc_config.CONFIG_PATH,
            "db_path": cc_db.DB_PATH,
            "thumb_root": ts.THUMB_ROOT,
            "winners_dir": ts.WINNERS_DIR,
            "competitors_dir": ts.COMPETITORS_DIR,
            "assets_dir": ts.ASSETS_DIR,
            "headshots_dir": ts.HEADSHOTS_DIR,
            "backgrounds_dir": ts.BACKGROUNDS_DIR,
            "foregrounds_dir": ts.FOREGROUNDS_DIR,
            "generations_dir": ts.GENERATIONS_DIR,
            "bridges_dir": ts.BRIDGES_DIR,
        }

        app_dir = tmp_home / ".clipcutter"
        app_dir.mkdir(parents=True, exist_ok=True)
        cc_config.APP_DIR = app_dir
        cc_config.CONFIG_PATH = app_dir / "config.json"
        cc_db.DB_PATH = app_dir / "clipcutter.db"

        sdir = app_dir / "thumbnail_studio"
        ts.THUMB_ROOT = sdir
        ts.WINNERS_DIR = sdir / "winners"
        ts.COMPETITORS_DIR = sdir / "competitors"
        ts.ASSETS_DIR = sdir / "assets"
        ts.HEADSHOTS_DIR = ts.ASSETS_DIR / "headshots"
        ts.BACKGROUNDS_DIR = ts.ASSETS_DIR / "backgrounds"
        ts.FOREGROUNDS_DIR = ts.ASSETS_DIR / "foregrounds"
        ts.GENERATIONS_DIR = sdir / "generations"
        ts.BRIDGES_DIR = sdir / "chatgpt_bridges"
        for d in (
            ts.THUMB_ROOT, ts.WINNERS_DIR, ts.COMPETITORS_DIR, ts.ASSETS_DIR,
            ts.HEADSHOTS_DIR, ts.BACKGROUNDS_DIR, ts.FOREGROUNDS_DIR,
            ts.GENERATIONS_DIR, ts.BRIDGES_DIR,
        ):
            d.mkdir(parents=True, exist_ok=True)

        cc_db.init_db()

    @classmethod
    def tearDownClass(cls):
        cls.cfg.APP_DIR = cls._orig_paths["cfg_app_dir"]
        cls.cfg.CONFIG_PATH = cls._orig_paths["cfg_config_path"]
        cls.db.DB_PATH = cls._orig_paths["db_path"]
        cls.ts.THUMB_ROOT = cls._orig_paths["thumb_root"]
        cls.ts.WINNERS_DIR = cls._orig_paths["winners_dir"]
        cls.ts.COMPETITORS_DIR = cls._orig_paths["competitors_dir"]
        cls.ts.ASSETS_DIR = cls._orig_paths["assets_dir"]
        cls.ts.HEADSHOTS_DIR = cls._orig_paths["headshots_dir"]
        cls.ts.BACKGROUNDS_DIR = cls._orig_paths["backgrounds_dir"]
        cls.ts.FOREGROUNDS_DIR = cls._orig_paths["foregrounds_dir"]
        cls.ts.GENERATIONS_DIR = cls._orig_paths["generations_dir"]
        cls.ts.BRIDGES_DIR = cls._orig_paths["bridges_dir"]
        if cls._orig_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = cls._orig_home
        cls._tmp.cleanup()

    def _make_png_bytes(self, w=200, h=200, color=(40, 120, 220, 255)) -> bytes:
        im = Image.new("RGBA", (w, h), color)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    def test_01_bootstrap_and_seeding(self):
        data = self.ts.get_studio_bootstrap()
        self.assertGreaterEqual(len(data["palettes"]), 6)
        self.assertGreaterEqual(len(data["archetypes"]), 6)
        self.assertGreaterEqual(len(data["prop_presets"]), 16)
        self.assertGreaterEqual(len(data["text_styles"]), 7)
        self.assertGreaterEqual(len(data["callout_presets"]), 4)
        self.assertEqual(data["engines"]["gemini_image_model"], "gemini-nano-banana-3")
        self.assertEqual(self.ts.GEMINI_IMAGE_MODELS[0], "gemini-nano-banana-3")
        self.assertIn("SOFI", data["ticker_brands"])
        self.assertIn("NBIS", data["ticker_brands"])
        self.assertIn("NVDA", data["ticker_brands"])
        self.assertGreaterEqual(len(data["backgrounds"]), 6)
        self.assertGreaterEqual(len(data["headshots"]), 4)
        self.assertGreaterEqual(len(data["winners"]), 12)
        self.assertGreaterEqual(len(data["competitors"]), 7)
        # Verify seeded references carry structured Copy-This-Vibe recipes
        labeled_winners = [w for w in data["winners"] if isinstance(w.get("recipe"), dict) and w["recipe"].get("prop_type")]
        labeled_comps = [c for c in data["competitors"] if isinstance(c.get("recipe"), dict) and c["recipe"].get("prop_type")]
        self.assertGreaterEqual(len(labeled_winners), 12)
        self.assertGreaterEqual(len(labeled_comps), 7)
        for bg in data["backgrounds"]:
            self.assertTrue(Path(bg["image_path"]).is_file())

    def test_02_youtube_csv_sync_and_pinning(self):
        res = self.ts.sync_youtube_winners(limit=12, download_images=False)
        self.assertTrue(res.get("ok"), res)
        self.assertGreaterEqual(res["synced"], 6)
        yt_rows = [w for w in res["winners"] if w["id"].startswith("yt_")]
        self.assertGreaterEqual(len(yt_rows), 6)
        first = yt_rows[0]
        self.assertGreater(first["ctr"], 0)
        pin_res = self.ts.update_library_item(first["id"], pinned=1)
        self.assertTrue(pin_res["ok"])
        self.assertEqual(pin_res["item"]["pinned"], 1)

    def test_03_competitor_swipe_upload_and_yt_id(self):
        self.assertEqual(self.ts._extract_yt_video_id("https://www.youtube.com/watch?v=hFfLn5oM3Ik"), "hFfLn5oM3Ik")
        self.assertEqual(self.ts._extract_yt_video_id("https://youtu.be/X6r7Lo0EIao?t=42"), "X6r7Lo0EIao")
        res = self.ts.add_competitor_swipe(
            image_bytes=self._make_png_bytes(640, 360),
            filename="sofi_ref.png",
            title="SoFi BUY THE FEAR?",
            archetype="big_stat_hero",
            note="Clean skewed white + red plates",
        )
        self.assertTrue(res["ok"])
        self.assertTrue(Path(res["item"]["image_path"]).is_file())

    def test_04_anti_anchor_concept_normalization(self):
        raw = {
            "strategy_note": "Contrast the Dec 9 blackout catch",
            "recommended_index": 0,
            "recommendation_reason": "Calendar tension + $35B stat matches Micron Golden Ref and urgency CTR lift (+47%).",
            "golden_ref_matched": "Micron $35B — WATCH THIS DATE",
            "analytics_signal": "Catalyst Date Urgency (+47% lift)",
            "concepts": [
                {
                    "concept_title": "Calendar Twist",
                    "archetype": "filing_zoom",
                    "prop_type": "calendar",
                    "text_style": "skewed_slab",
                    "verdict_color": "red",
                    "face_position": "right",
                    "logo_mode": "white",
                    "callouts": [
                        {"type": "hand_oval", "color": "white", "target_note": "Circle Dec 9 on calendar"},
                        {"type": "curved_arrow", "color": "red", "target_note": "Point to circled date"},
                    ],
                    "palette_id": "micron_tech_blue",
                    "overlay_line1": "NOT",
                    "overlay_line2": "DEC 9!",
                    "stat_badge": "$35B",
                    "headshot_id": "hs_hand_on_chin",
                    "headshot_emotion": "skeptical",
                    "proof_idea": "Tilted dark December calendar",
                    "composition_brief": "Dark chip BG with tilted calendar",
                    "why_click": "Creates immediate date curiosity",
                },
                {
                    "concept_title": "Repeating Title Test",
                    "archetype": "invalid_arch",
                    "prop_type": "custom",
                    "text_style": "word_behind_face",
                    "face_position": "center",
                    "logo_mode": "hide",
                    "palette_id": "invalid_pal",
                    "overlay_line1": "MICRON",
                    "overlay_line2": "BUYBACK",
                    "headshot_emotion": "calm",
                    "proof_idea": "Bespoke glowing HBM wafer stack",
                    "composition_brief": "Bespoke visual outside catalog",
                    "why_click": "Test overlap check & custom prop freedom",
                },
            ],
        }
        hs = self.ts.get_studio_bootstrap()["headshots"]
        norm = self.ts._normalize_concepts(raw, "Micron's $35B BUYBACK Unlocks Dec 9", hs, "claude")
        self.assertEqual(len(norm["concepts"]), 2)
        self.assertTrue(norm["concepts"][0]["is_recommended"])
        self.assertFalse(norm["concepts"][1]["is_recommended"])
        self.assertIn("urgency CTR", norm["recommendation_reason"])
        self.assertEqual(norm["golden_ref_matched"], "Micron $35B — WATCH THIS DATE")
        self.assertEqual(norm["concepts"][0]["archetype"], "filing_zoom")
        self.assertEqual(norm["concepts"][0]["prop_type"], "calendar")
        self.assertEqual(norm["concepts"][0]["text_style"], "skewed_slab")
        self.assertEqual(len(norm["concepts"][0]["callouts"]), 2)
        self.assertEqual(norm["concepts"][0]["callouts"][0]["type"], "hand_oval")
        self.assertEqual(norm["concepts"][1]["archetype"], "face_stat")
        self.assertEqual(norm["concepts"][1]["prop_type"], "custom")
        self.assertEqual(norm["concepts"][1]["text_style"], "word_behind_face")
        self.assertEqual(norm["concepts"][1]["face_position"], "center")
        self.assertIn("BUYBACK", norm["concepts"][1]["title_overlap_words"])

    def test_05_clean_plate_pixel_locked_headshot_compositor(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            plate = td_p / "clean_plate.png"
            Image.new("RGB", (1376, 768), (8, 22, 56)).save(plate, "PNG")
            hs_path = Path(self.ts.get_studio_bootstrap()["headshots"][0]["image_path"])
            out = td_p / "composited.png"
            self.ts.composite_clean_plate_with_headshot(
                plate, hs_path, out,
                placement={"x": 58, "y": 8, "w": 42, "h": 90, "flipX": True},
                palette_id="royal_navy_gold",
            )
            self.assertTrue(out.is_file())
            with Image.open(out) as im:
                self.assertEqual(im.size, (1280, 720))

    def test_06_external_import_star_and_ab_export(self):
        g = self.ts.upload_external_generation(
            image_bytes=self._make_png_bytes(1600, 900, (15, 35, 70, 255)),
            filename="chatgpt_v1.png",
            overlay_text="WATCH THIS / DATE",
        )
        self.assertEqual(g["status"], "done")
        with Image.open(g["image_path"]) as im:
            self.assertEqual(im.size, (1280, 720))
        starred = self.ts.toggle_star_generation(g["id"], True)
        self.assertEqual(starred["generation"]["starred"], 1)
        exp = self.ts.export_test_and_compare([g["id"]], reveal=False)
        self.assertTrue(exp["ok"])
        self.assertEqual(len(exp["exported"]), 1)
        self.assertTrue(Path(exp["exported"][0]).is_file())
        self.assertLess(Path(exp["exported"][0]).stat().st_size, 2 * 1024 * 1024)
        own = Path.home() / "ClipCutter_Thumbnails"
        self.assertEqual(Path(exp["folder"]), own)  # never the Desktop, which macOS can block

        with tempfile.TemporaryDirectory() as d:
            linked = Path(d) / "video"
            linked.mkdir()
            with self.ts.with_db() as conn:
                conn.execute("INSERT INTO producer_projects (id, title, ticker, folder_path) VALUES ('exp1', 'T', 'BMNR', ?)", (str(linked),))
                conn.commit()
            exp = self.ts.export_test_and_compare([g["id"]], "exp1", reveal=False)
            self.assertIn(linked, Path(exp["folder"]).parents)
            linked.joinpath("05_Packaging/Thumbnails/Test_And_Compare").chmod(0o500)
            exp = self.ts.export_test_and_compare([g["id"]], "exp1", reveal=False)
            self.assertEqual(Path(exp["folder"]), own)  # a blocked video folder still gets an export
            self.assertEqual(len(exp["exported"]), 1)

    def test_07_style_dna_persistence(self):
        saved = self.ts.save_style_dna({"max_words": 3, "default_palette": "micron_tech_blue"})
        self.assertEqual(saved["max_words"], 3)
        self.assertEqual(self.ts.get_style_dna()["default_palette"], "micron_tech_blue")

    def test_08_flask_api_routes(self):
        try:
            import flask  # noqa: F401
        except ImportError:
            self.skipTest("Flask not installed in this interpreter")

        import clipcutter as cc

        # Ensure clipcutter uses our isolated APP_DIR / DB_PATH during this test
        cc.app.config["TESTING"] = True
        orig_cc_app_dir = cc.APP_DIR
        cc.APP_DIR = self.cfg.APP_DIR
        try:
            client = cc.app.test_client()
            r = client.get("/api/thumb-studio/bootstrap")
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            boot = r.get_json()
            self.assertTrue(boot["ok"])
            self.assertGreaterEqual(len(boot["headshots"]), 4)
            self.assertGreaterEqual(len(boot["backgrounds"]), 6)

            r_dna = client.post("/api/thumb-studio/style-dna", json={"max_words": 4, "default_palette": "royal_navy_gold"})
            self.assertEqual(r_dna.status_code, 200)
            self.assertEqual(r_dna.get_json()["style_dna"]["max_words"], 4)

            # Verify /api/thumb-studio/file serves seeded assets safely and blocks /etc/passwd
            bg_path = boot["backgrounds"][0]["image_path"]
            r_img = client.get(f"/api/thumb-studio/file?path={bg_path}")
            self.assertEqual(r_img.status_code, 200)
            r_img.close()
            r_block = client.get("/api/thumb-studio/file?path=/etc/passwd")
            self.assertIn(r_block.status_code, (403, 404))

            # Verify external upload + star + export-ab over HTTP
            r_up = client.post(
                "/api/thumb-studio/generations/upload",
                data={
                    "file": (io.BytesIO(self._make_png_bytes(1280, 720, (20, 40, 80, 255))), "ext.png"),
                    "overlay_text": "WATCH THIS / DATE",
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(r_up.status_code, 200, r_up.get_data(as_text=True))
            gen_id = r_up.get_json()["id"]

            r_star = client.post(f"/api/thumb-studio/generations/{gen_id}/star", json={"starred": True})
            self.assertEqual(r_star.status_code, 200)
            self.assertEqual(r_star.get_json()["generation"]["starred"], 1)

            r_exp = client.post("/api/thumb-studio/export-ab", json={"gen_ids": [gen_id], "reveal": False})
            self.assertEqual(r_exp.status_code, 200)
            self.assertTrue(r_exp.get_json()["ok"])

            # Verify Tier 1-4 Wordmark + Series Banner, Sparkline, BG Removal, and Direct Canvas Save HTTP routes
            r_wm = client.get("/api/thumb-studio/wordmark/NVDA")
            self.assertEqual(r_wm.status_code, 200)
            wm = r_wm.get_json()
            self.assertTrue(wm["ok"])
            self.assertTrue(wm["svg_white_uri"].startswith("data:image/svg+xml;base64,"))
            self.assertTrue(wm["svg_banner_uri"].startswith("data:image/svg+xml;base64,"))
            self.assertEqual(wm["name"], "NVIDIA")

            r_nbis = client.get("/api/thumb-studio/wordmark/NBIS")
            self.assertEqual(r_nbis.status_code, 200)
            nbis_wm = r_nbis.get_json()
            self.assertTrue(nbis_wm["ok"])
            self.assertEqual(nbis_wm["tier"], 1)
            self.assertTrue(nbis_wm["svg_banner_uri"].startswith("data:image/svg+xml;base64,"))

            r_sp = client.get("/api/thumb-studio/sparkline/NVDA?range=6mo")
            self.assertEqual(r_sp.status_code, 200)
            sp = r_sp.get_json()
            self.assertTrue(sp["ok"])
            self.assertGreaterEqual(len(sp["points"]), 5)

            # BG Removal on a synthetic white-background subject image
            im_bg = Image.new("RGB", (200, 200), (255, 255, 255))
            for y in range(60, 140):
                for x in range(60, 140):
                    im_bg.putpixel((x, y), (30, 80, 190))
            buf_bg = io.BytesIO()
            im_bg.save(buf_bg, "PNG")
            r_rm = client.post(
                "/api/thumb-studio/remove-bg",
                data={"file": (io.BytesIO(buf_bg.getvalue()), "ceo.png"), "label": "CEO Cutout"},
                content_type="multipart/form-data",
            )
            self.assertEqual(r_rm.status_code, 200, r_rm.get_data(as_text=True))
            rm_asset = r_rm.get_json()["asset"]
            self.assertTrue(Path(rm_asset["image_path"]).is_file())
            with Image.open(rm_asset["image_path"]) as cut_im:
                self.assertEqual(cut_im.mode, "RGBA")
                self.assertLess(cut_im.width, 160)

            # Direct Studio Save (No AI, 0.1s)
            import base64 as _b64
            b64_png = "data:image/png;base64," + _b64.b64encode(self._make_png_bytes(1280, 720, (8, 22, 54, 255))).decode("ascii")
            r_ds = client.post(
                "/api/thumb-studio/direct-save",
                json={"image_b64": b64_png, "overlay_line1": "WATCH THIS", "overlay_line2": "DATE", "archetype": "filing_zoom"},
            )
            self.assertEqual(r_ds.status_code, 200, r_ds.get_data(as_text=True))
            ds_gen = r_ds.get_json()
            self.assertEqual(ds_gen["engine"], "direct_studio")
            self.assertEqual(ds_gen["status"], "done")
            self.assertTrue(Path(ds_gen["image_path"]).is_file())
        finally:
            cc.APP_DIR = orig_cc_app_dir

    def test_09_title_brief_5components_and_render_prompt_dna(self):
        # 1. OpenAI GPT Image 2.6 upgrade + Full AI default + 5-component catalog in bootstrap
        boot = self.ts.get_studio_bootstrap()
        self.assertEqual(boot["default_face_mode"], "full_ai")
        self.assertEqual(boot["engines"]["openai_image_model"], "gpt-image-2.6-flare")
        self.assertIn("gpt-image-2.6-sunburst", boot["engines"]["openai_image_models"])
        self.assertIn("highlight_modes", boot["component_options"])
        self.assertIn("puzzle_roles", boot["component_options"])

        # 2. Do-Not-Spoil automatic hide-branding detection for mystery/hidden-asset titles
        brief_hidden = self.ts.derive_title_brief(
            title="I'm BUYING This AI Semiconductor Stock BEFORE 2027",
            ticker="AVGO",
            pkg={"title_locked": True, "title_brief": {"thumbnail_hook": "BUYING BEFORE 2027"}},
        )
        self.assertTrue(brief_hidden["title_locked"])
        self.assertTrue(brief_hidden["hide_ticker_branding"])
        self.assertIn("DO NOT put the company name", brief_hidden["do_not_spoil_note"])

        # Named-company title keeps branding allowed
        brief_named = self.ts.derive_title_brief(
            title="Nebius Investors Are WRONG...",
            ticker="NBIS",
            pkg={"title_locked": True},
        )
        self.assertFalse(brief_named["hide_ticker_branding"])

        # 3. Render prompt DNA: ZERO literal "/" slash, straight upright red box, Do-Not-Spoil guard, & Surgical Refinement mode
        comps = {
            "background": {"mode": "topic_scene", "description": "Dark glowing green circuit board", "palette_id": "bullish_emerald"},
            "headshot": {"headshot_id": "hs_calm_right", "emotion": "serious", "position": "right", "pop_glow": "emerald_green"},
            "text": {"line1": "BUYING", "line2": "BEFORE 2027", "highlight_mode": "two_tone", "highlight_word": "2027"},
            "focal_point": {"type": "mystery_object", "description": "Unbranded dark silicon chip with giant white ?", "hide_branding": True},
            "accessories": {"circle": True, "arrow": True, "emoji": "", "note": "Circle chip + white arrow"},
        }
        prompt_v1 = self.ts._build_render_prompt(
            overlay_line1="BUYING",
            overlay_line2="BEFORE 2027",
            stat_badge="",
            palette_id="bullish_emerald",
            archetype="face_stat",
            proof_idea="Unbranded chip with ?",
            composition_brief="",
            face_mode="full_ai",
            has_rough_comp=False,
            style_dna={},
            components=comps,
            title_brief=brief_hidden,
            is_refinement=False,
        )
        self.assertNotIn("BUYING / BEFORE 2027", prompt_v1)
        self.assertIn('Line 1 (top): "BUYING"', prompt_v1)
        self.assertIn('Line 2 (bottom, EXACT SAME FONT HEIGHT as Line 1): "BEFORE 2027"', prompt_v1)
        self.assertIn("DO NOT draw any company name", prompt_v1)
        self.assertIn("STRICT COLOR HARMONY", prompt_v1)
        self.assertIn("STRICT EQUAL ROW-HEIGHT RULE", prompt_v1)
        self.assertTrue(self.ts.TYPO_ANCHOR_D_PATH.is_file())

        # Red box = white text; Green & Yellow box = PURE BLACK text; plus Soft Gradient, Metallic Glow & Tannor Dual variations
        comps_red = dict(comps)
        comps_red["text"] = {"line1": "NOT", "line2": "GOOD", "highlight_color": "red", "box_shape": "sharp_rect", "text_finish": "clean_matte", "highlight_word": "GOOD"}
        prompt_red = self.ts._build_render_prompt(
            overlay_line1="NOT", overlay_line2="GOOD", stat_badge="", palette_id="crash_crimson",
            archetype="face_stat", proof_idea="Testimony card", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={}, components=comps_red,
        )
        self.assertIn("STRAIGHT, UPRIGHT", prompt_red)
        self.assertIn("crisp WHITE", prompt_red)

        comps_green = dict(comps)
        comps_green["text"] = {"line1": "BIG NEWS", "line2": "2027 FIXED?", "highlight_color": "green", "box_shape": "soft_gradient", "text_finish": "metallic_glow", "highlight_word": "FIXED?"}
        prompt_green = self.ts._build_render_prompt(
            overlay_line1="BIG NEWS", overlay_line2="2027 FIXED?", stat_badge="", palette_id="bullish_emerald",
            archetype="face_stat", proof_idea="NEBIUS banner", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={}, components=comps_green,
        )
        self.assertIn("PURE BLACK (#0A0D12)", prompt_green)
        self.assertIn("SOFT GRADIENT HIGHLIGHT PLATE", prompt_green)
        self.assertIn("METALLIC SHIMMER & LUMINOUS GLOW FINISH", prompt_green)

        comps_angled = dict(comps)
        comps_angled["text"] = {"line1": "IN", "line2": "2027?!", "highlight_color": "yellow", "box_shape": "tannor_skew_dual", "text_finish": "clean_matte", "highlight_word": "2027?!"}
        prompt_angled = self.ts._build_render_prompt(
            overlay_line1="IN", overlay_line2="2027?!", stat_badge="", palette_id="sofi_teal",
            archetype="face_stat", proof_idea="SoFi banner", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={}, components=comps_angled,
        )
        self.assertIn("ANGLED SKEWED DUAL-BOX", prompt_angled)
        self.assertNotIn("TANNOR", prompt_angled)
        self.assertIn("PURE BLACK (#0A0D12)", prompt_angled)

        # Hide Ticker/Logo on Cliff Chart MUST explicitly ban substitute candlestick/corner icons
        prompt_no_badge = self.ts._build_render_prompt(
            overlay_line1="WATCH", overlay_line2="THIS", stat_badge="", palette_id="crash_crimson",
            archetype="chart_shock", proof_idea="Red cliff drop", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={},
            components={
                "background": {"mode": "dark_grid", "description": "", "palette_id": "crash_crimson"},
                "headshot": {"position": "right", "pop_glow": "back_glow_halo"},
                "text": {"line1": "WATCH", "line2": "THIS", "highlight_color": "red", "box_shape": "sharp_rect", "text_finish": "clean_matte", "highlight_word": "THIS"},
                "focal_point": {"type": "chart_cliff", "description": "Red cliff drop", "hide_branding": True},
                "accessories": {"circle": False, "arrow": False, "emoji": "", "note": ""},
            },
        )
        self.assertIn("ZERO candlestick icons", prompt_no_badge)
        self.assertNotIn("flat ticker/brand icon top-left", prompt_no_badge)

        # Surgical refinement mode preserves parent image
        prompt_v2 = self.ts._build_render_prompt(
            overlay_line1="AI BREAKS", overlay_line2="CRYPTO?", stat_badge="", palette_id="royal_navy_gold",
            archetype="chart_shock", proof_idea="Red cliff chart", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={},
            tweak_note="Add ? after CRYPTO and move circle to top of cliff.",
            components=comps, is_refinement=True,
        )
        self.assertIn("SURGICAL THUMBNAIL REVISION", prompt_v2)
        self.assertIn("Add ? after CRYPTO", prompt_v2)

        # Locked Components 3 (HS-C Back-Glow Halo), 4 (FP-A..D), and 5 (Earned A->B Accessories)
        glow_ids = [g["id"] for g in boot["component_options"]["pop_glows"]]
        self.assertEqual(glow_ids, ["back_glow_halo", "neutral_backlight", "none"])
        focal_ids = [f["id"] for f in boot["component_options"]["focal_types"]]
        self.assertEqual(focal_ids[:4], ["brand_banner", "chart_cliff", "mystery_object", "document_quote"])
        self.assertEqual(len(boot["studio_packs"]["backdrops"]), 4)
        self.assertEqual(len(boot["studio_packs"]["grids"]), 4)
        self.assertEqual(len(boot["studio_packs"]["props"]), 3)

        prompt_fpa = self.ts._build_render_prompt(
            overlay_line1="$45B", overlay_line2="DILUTED?", stat_badge="", palette_id="crash_crimson",
            archetype="face_stat", proof_idea="Large lime NEBIUS banner", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={},
            components={
                "background": {"mode": "topic_scene", "description": "Dark AI server racks", "palette_id": "crash_crimson"},
                "headshot": {"position": "right", "pop_glow": "back_glow_halo"},
                "text": {"line1": "$45B", "line2": "DILUTED?", "highlight_color": "red", "box_shape": "sharp_rect", "text_finish": "clean_matte", "highlight_word": "DILUTED?"},
                "focal_point": {"type": "brand_banner", "description": "Large lime NEBIUS pill banner", "hide_branding": False},
                "accessories": {"circle": False, "arrow": False, "emoji": "", "note": ""},
            },
        )
        self.assertIn("back-glow halo (HS-C)", prompt_fpa)
        self.assertIn("FP-A LOCKED LARGE BRAND BANNER", prompt_fpa)
        self.assertIn("5. ACCESSORIES (LOCKED CLEAN): NONE", prompt_fpa)

        prompt_fpb = self.ts._build_render_prompt(
            overlay_line1="AI BREAKS", overlay_line2="CRYPTO?", stat_badge="", palette_id="crash_crimson",
            archetype="chart_shock", proof_idea="Red cliff drop + flat BTC icon", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={},
            components={
                "background": {"mode": "dark_grid", "description": "", "palette_id": "crash_crimson"},
                "headshot": {"position": "right", "pop_glow": "back_glow_halo"},
                "text": {"line1": "AI BREAKS", "line2": "CRYPTO?", "highlight_color": "none", "box_shape": "none", "text_finish": "clean_matte"},
                "focal_point": {"type": "chart_cliff", "description": "Red cliff drop + flat BTC icon", "hide_branding": False},
                "accessories": {"circle": True, "arrow": True, "emoji": "", "note": "Circle peak + arrow from headline"},
            },
        )
        self.assertIn("FP-B LOCKED BORDERLESS CLIFF CHART", prompt_fpb)
        self.assertIn("STARTING FROM ABOVE THE LOWER-LEFT HEADLINE", prompt_fpb)
        self.assertIn("STRICT A->B CONNECTION", prompt_fpb)

        prompt_fpd = self.ts._build_render_prompt(
            overlay_line1="WATCH THIS", overlay_line2="DATE?", stat_badge="", palette_id="royal_navy_gold",
            archetype="filing_zoom", proof_idea="DECEMBER 9 calendar", composition_brief="",
            face_mode="full_ai", has_rough_comp=False, style_dna={},
            components={
                "background": {"mode": "dark_grid", "description": "", "palette_id": "royal_navy_gold"},
                "headshot": {"position": "right", "pop_glow": "back_glow_halo"},
                "text": {"line1": "WATCH THIS", "line2": "DATE?", "highlight_color": "yellow", "box_shape": "sharp_rect", "text_finish": "clean_matte", "highlight_word": "DATE?"},
                "focal_point": {"type": "document_quote", "description": "DECEMBER 9 calendar", "hide_branding": False},
                "accessories": {"circle": True, "arrow": True, "emoji": "", "note": "Circle 9"},
            },
        )
        self.assertIn("FP-D LOCKED CATALYST CALENDAR / FILING CARD", prompt_fpd)
        self.assertIn("ANTI-REDUNDANCY", prompt_fpd)

    def test_10_x_research_upgrades_packs_1_2_3(self):
        import cc_motion as cm
        import cc_shorts_director as sd
        import cc_title_lab as tl
        import cc_x_threads as xt

        # Pack 1A: 12 Finance Outlier Thumbnail Formats + normalization
        self.assertEqual(len(self.ts.FINANCE_THUMBNAIL_FORMATS), 12)
        hs = self.ts.get_studio_bootstrap()["headshots"]
        norm = self.ts._normalize_concepts(
            {
                "concepts": [
                    {
                        "concept_title": "Test Angle",
                        "outlier_format": "dashboard_receipt",
                        "overlay_line1": "$118B",
                        "overlay_line2": "CATCH?",
                        "puzzle_role": "complete_story",
                    }
                ]
            },
            "Nvidia's Hidden Risk",
            hs,
            "claude",
        )
        self.assertEqual(norm["concepts"][0]["outlier_format"], "dashboard_receipt")
        self.assertEqual(norm["concepts"][0]["outlier_format_label"], "Dashboard Receipt")

        # Pack 1B: Contradiction Hook & 50-char Mobile Truncation in Title Lab prompt
        title_prompt = tl.build_title_race_prompt(
            topic="NVDA Q3 Breakdown",
            ticker="NVDA",
            script_excerpt="Nvidia disclosed $118B in guarantees.",
            philosophy_id="concise",
        )
        self.assertIn("Contradiction", title_prompt)
        self.assertIn("<= 50 characters", title_prompt)

        # Pack 2: Anti-Slop broadcast guardrails in Long-Form & Shorts AI Directors
        lf_prompt = cm.build_director_prompt([{"start": 0.0, "end": 12.0, "keep": True, "text": "Nvidia revenue hit 35 billion."}])
        self.assertIn("ANTI-SLOP", lf_prompt)
        sh_prompt = sd._build_shorts_director_prompt(
            ticker="NVDA", title="NVDA Test", total_dur=45.0, timed_transcript="[0.0s] Nvidia disclosed $118B."
        )
        self.assertIn("ANTI-SLOP", sh_prompt)

        # Pack 3: X Threads 4-Part Hook Scorecard + hook_variants schema
        self.assertIn("hook_variants", xt.X_THREAD_SCHEMA["properties"])
        strong = xt.score_x_hook(
            "Nvidia quietly buried a $118B risk in its Q3 10-Q.\n\nMost investors missed the catch — here's the math before 2027:"
        )
        self.assertEqual(strong["score"], 100)
        self.assertEqual(strong["grade"], "strong")
        self.assertTrue(all(c["passed"] for c in strong["checks"]))

        sloppy = xt.score_x_hook("Let's dive in! 🔥🚨 This is a huge game changer for the market right now and everyone needs to read this very long rambling opening sentence that never ends.")
        self.assertLess(sloppy["score"], 50)
        self.assertTrue(len(sloppy["slop_warnings"]) >= 2)

    def test_11_2027_outlier_net_new_additions(self):
        """Verify 100% net-new 2027 outlier upgrades in Title Lab & Thumbnail Studio (zero removals!)."""
        import cc_title_lab as tl
        import cc_thumbnail_studio as ts

        # 1. Title Lab: word_count, Finance 6-9w sweet spot, First-Person (+30%), standalone Suspense Ellipsis (...)
        res = tl.score_title_against_playbook("I Read Nvidia's 10-Q Filing...", ticker="NVDA")
        self.assertEqual(res["word_count"], 5)
        labels = [c["label"] for c in res["checks"]]
        self.assertTrue(any("5w (Finance Sweet Spot)" in l for l in labels), f"Missing word-count check: {labels}")
        self.assertTrue(any("First-Person (+30%)" in l for l in labels), f"Missing first-person check: {labels}")
        self.assertTrue(any("Suspense Ellipsis" in l for l in labels), f"Missing ellipsis check: {labels}")

        wordy = tl.score_title_against_playbook(
            "Nvidia Just Announced Something Really Big Today That Every Single Retail Investor Needs To Watch Closely Now",
            ticker="NVDA",
        )
        self.assertGreaterEqual(wordy["word_count"], 12)
        self.assertTrue(any("Wordy" in c["label"] for c in wordy["checks"]))

        # 2. Thumbnail Studio: strictly additive options (existing binary_question & 7 focal_types preserved!)
        focal_ids = {x["id"] for x in ts.COMPONENT_OPTIONS["focal_types"]}
        for orig in ("brand_banner", "chart_cliff", "mystery_object", "document_quote", "chart_dip", "ceo_or_photo", "topic_visual"):
            self.assertIn(orig, focal_ids)
        self.assertIn("blurred_ticker", focal_ids)

        role_ids = {x["id"] for x in ts.COMPONENT_OPTIONS["puzzle_roles"]}
        for orig in ("complete_story", "binary_question", "concrete_stakes", "double_down", "visual_anchor"):
            self.assertIn(orig, role_ids)
        self.assertIn("one_word_verdict", role_ids)
        self.assertIn("curiosity_blur_loop", role_ids)

        # 3. Concept normalization includes has_question & title_overlap_words without breaking existing fields
        hs = ts.get_studio_bootstrap()["headshots"]
        norm = ts._normalize_concepts(
            {
                "concepts": [
                    {
                        "concept_title": "Redacted Buy Loop",
                        "focal_type": "blurred_ticker",
                        "puzzle_role": "curiosity_blur_loop",
                        "overlay_line1": "BUY",
                        "overlay_line2": "HERE?",
                        "headshot_emotion": "serious",
                        "proof_idea": "Blurred brokerage order card",
                    }
                ]
            },
            "Why I Bought This AI Stock...",
            hs,
            "claude",
        )
        c0 = norm["concepts"][0]
        self.assertEqual(c0["components"]["focal_point"]["type"], "blurred_ticker")
        self.assertEqual(c0["puzzle_role"], "curiosity_blur_loop")
        self.assertTrue(c0["has_question"])


if __name__ == "__main__":
    unittest.main()
