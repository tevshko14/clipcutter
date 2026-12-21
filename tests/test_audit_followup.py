"""Regression tests for the 19 follow-up audit items (P1-14, P2-32..38, P3-7..17) and unchecked modules."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
import wave
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

import cc_autolive
import cc_glossary
import cc_gpu_mem
import cc_llm_editor
import cc_producer
import cc_roughcut
import cc_shorts
import cc_title_lab
import cc_whatsapp
import clipcutter


class TestAuditFollowup(unittest.TestCase):
    # ---------- P1-14: agy sandbox & plan mode ----------
    def test_p1_14_producer_call_agy_uses_sandbox_not_skip_permissions(self):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            m = mock.Mock()
            m.returncode = 0
            m.stdout = json.dumps({"structured_output": {"ok": True}})
            m.stderr = ""
            return m

        with mock.patch.object(cc_producer, "get_agy_bin", return_value="/usr/local/bin/agy"), \
             mock.patch.object(cc_producer.subprocess, "run", side_effect=fake_run):
            _, data = cc_producer.call_agy("Return JSON", {"type": "object"})

        self.assertEqual(data, {"ok": True})
        cmd = captured["cmd"]
        self.assertIn("--sandbox", cmd)
        self.assertIn("--disable-slash-commands", cmd)
        self.assertIn("--mode", cmd)
        self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
        self.assertNotIn("--dangerously-skip-permissions", cmd)

    def test_p1_14_title_lab_call_agy_uses_sandbox_not_skip_permissions(self):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            m = mock.Mock()
            m.returncode = 0
            m.stdout = json.dumps({"structured_output": {"titles": []}})
            m.stderr = ""
            return m

        with mock.patch.object(cc_title_lab.subprocess, "run", side_effect=fake_run):
            data, _ = cc_title_lab._call_agy_json("Return JSON", {"type": "object"}, "/usr/local/bin/agy")

        self.assertEqual(data, {"titles": []})
        cmd = captured["cmd"]
        self.assertIn("--sandbox", cmd)
        self.assertIn("--disable-slash-commands", cmd)
        self.assertIn("--mode", cmd)
        self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
        self.assertNotIn("--dangerously-skip-permissions", cmd)

    # ---------- P2-38: Package ZIP size, count & traversal limits ----------
    def test_p2_38_safe_extract_package_zip_limits_and_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)

            # 1. Path traversal rejected
            z_slip = td_p / "slip.zip"
            with zipfile.ZipFile(z_slip, "w") as zf:
                zf.writestr("../escape.txt", "boom")
            with self.assertRaises(ValueError):
                clipcutter._safe_extract_package_zip(z_slip, td_p / "out_slip")

            # 2. File count limit rejected
            z_many = td_p / "many.zip"
            with zipfile.ZipFile(z_many, "w") as zf:
                for i in range(6):
                    zf.writestr(f"f{i}.txt", "x")
            with self.assertRaises(ValueError):
                clipcutter._safe_extract_package_zip(z_many, td_p / "out_many", max_files=5)

            # 3. Uncompressed byte limit rejected
            z_big = td_p / "big.zip"
            with zipfile.ZipFile(z_big, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("big.txt", "A" * 5000)
            with self.assertRaises(ValueError):
                clipcutter._safe_extract_package_zip(z_big, td_p / "out_big", max_total_bytes=1000)

            # 4. Valid zip extracts cleanly
            z_ok = td_p / "ok.zip"
            with zipfile.ZipFile(z_ok, "w") as zf:
                zf.writestr("slides/s1.txt", "hello")
            out_ok = td_p / "out_ok"
            clipcutter._safe_extract_package_zip(z_ok, out_ok)
            self.assertEqual((out_ok / "slides" / "s1.txt").read_text(), "hello")

    # ---------- P2-34: Concurrent motion plan edits preserved on generate ----------
    def test_p2_34_motion_generate_preserves_concurrent_edits(self):
        jid = "rc_p234_test"
        with clipcutter.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
            conn.execute(
                """INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, settings_json, motion_json, created_at)
                   VALUES (?, 'ready', '/tmp/fake.mp4', ?, ?, ?, ?)""",
                (
                    jid,
                    json.dumps({"units": [{"uid": "u1", "text": "Revenue grew 50%", "start": 0.0, "end": 3.0}]}),
                    json.dumps({}),
                    json.dumps({"style_preset": "navy_gold", "cues": []}),
                    time.time(),
                ),
            )
            conn.commit()

        def fake_generate_motion_cues(*args, **kwargs):
            # Simulate a concurrent user edit arriving while AI is still running
            with clipcutter.with_db() as conn:
                conn.execute(
                    "UPDATE roughcut_jobs SET motion_json = ? WHERE id = ?",
                    (
                        json.dumps({
                            "style_preset": "obsidian_cyan",
                            "music_mode": "manual",
                            "music_track": "custom.mp3",
                            "cues": [
                                {"id": "cu_user_1", "user_custom": True, "template": "stat_card", "tl_start": 10.0, "tl_end": 14.0}
                            ],
                        }),
                        jid,
                    ),
                )
                conn.commit()
            return (
                [{"id": "cu_ai_1", "template": "stat_card", "tl_start": 1.0, "tl_end": 4.0}],
                "mock-director",
            )

        try:
            client = clipcutter.app.test_client()
            with mock.patch.object(clipcutter.mot, "generate_motion_cues", side_effect=fake_generate_motion_cues):
                resp = client.post(
                    f"/api/roughcut/jobs/{jid}/motion/generate",
                    base_url="http://127.0.0.1:5557",
                    headers={"Origin": "http://127.0.0.1:5557"},
                    json={"provider": "gemini", "api_key": "fake-key"},
                )
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            body = resp.get_json()
            motion = body["motion"]
            self.assertEqual(motion["style_preset"], "obsidian_cyan")
            self.assertEqual(motion["music_mode"], "manual")
            self.assertEqual(motion["music_track"], "custom.mp3")
            cue_ids = [c["id"] for c in motion["cues"]]
            self.assertIn("cu_ai_1", cue_ids)
            self.assertIn("cu_user_1", cue_ids)
        finally:
            with clipcutter.with_db() as conn:
                conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
                conn.commit()

    # ---------- P2-35: Color grade failure returns visible warning ----------
    def test_p2_35_color_grade_failure_returns_warning(self):
        jid = "rc_p235_test"
        with tempfile.TemporaryDirectory() as td:
            src_vid = Path(td) / "src.mp4"
            src_vid.write_bytes(b"fake_mp4")
            with clipcutter.with_db() as conn:
                conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
                conn.execute(
                    """INSERT INTO roughcut_jobs
                       (id, status, video_path, cfr_path, analysis_json, settings_json, video_info_json,
                        prevet_json, motion_json, created_at)
                       VALUES (?, 'ready', ?, ?, ?, ?, ?, '{}', '{}', ?)""",
                    (
                        jid,
                        str(src_vid),
                        str(src_vid),
                        json.dumps({"units": [{"uid": "u1", "text": "hello", "start": 0.0, "end": 2.0}]}),
                        json.dumps({"color_look": "look1"}),
                        json.dumps({"fps": 30.0, "duration": 2.0, "width": 1920, "height": 1080}),
                        time.time(),
                    ),
                )
                conn.commit()
            try:
                fake_tl = {"clips": [{"tl_start": 0.0, "tl_end": 2.0, "src_start": 0.0, "src_end": 2.0, "unit_ids": ["u1"]}], "total_duration": 2.0}
                with mock.patch.object(clipcutter.color_eng, "render_graded_video_if_needed", side_effect=RuntimeError("LUT file corrupt")), \
                     mock.patch.object(clipcutter.rc, "build_timeline", return_value=fake_tl), \
                     mock.patch.object(clipcutter.rc, "export_fcpxml", return_value=str(Path(td) / "out.fcpxml")), \
                     mock.patch.object(clipcutter.rc, "export_srt", return_value=str(Path(td) / "out.srt")), \
                     mock.patch.object(clipcutter.rc, "export_markers_edl", return_value=""):
                    res, code = clipcutter._run_roughcut_export_core(
                        jid,
                        {"mode": "dual_track", "color_look": "look1", "auto_open_resolve": False, "auto_publish_kit": False},
                    )
                self.assertEqual(code, 200)
                self.assertTrue(res.get("warning"), "Expected non-empty color-grade fallback warning")
                self.assertIn("ungraded", res["warning"].lower())
            finally:
                with clipcutter.with_db() as conn:
                    conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
                    conn.commit()

    # ---------- P2-32: WhatsApp dedup_key sent to bridge ----------
    def test_p2_32_whatsapp_send_includes_stable_dedup_key(self):
        captured = {}

        def fake_bridge_req(method, path, payload=None, timeout=15.0):
            captured["method"] = method
            captured["path"] = path
            captured["payload"] = payload
            return {"ok": True, "message_id": "m1"}

        cfg = {
            "enabled": True,
            "group_jid": "120363000000@g.us",
            "group_name": "Mods",
        }
        with mock.patch.object(cc_whatsapp, "get_saved_settings", return_value=cfg), \
             mock.patch.object(cc_whatsapp.whatsapp, "ensure_bridge_running", return_value=(True, "")), \
             mock.patch.object(cc_whatsapp.whatsapp, "_bridge_request", side_effect=fake_bridge_req), \
             mock.patch.object(cc_whatsapp, "record_notification"):
            out = cc_whatsapp.whatsapp.notify_stream_now(
                video_id="dQw4w9WgXcQ",
                title="Power Hour",
                url="https://youtu.be/dQw4w9WgXcQ",
                scheduled_ts=1797622200,
                live_status="is_upcoming",
            )
        self.assertTrue(out.get("ok"))
        self.assertEqual(captured["path"], "/send")
        self.assertEqual(captured["payload"]["dedup_key"], "120363000000@g.us:dQw4w9WgXcQ:is_upcoming")

    # ---------- P2-33: Auto-live blank-URL guard & rowcount race guard ----------
    def test_p2_33_autolive_does_not_claim_blank_url_when_series_unknown(self):
        sid = "live_p233_blank"
        with clipcutter.with_db() as conn:
            # Close any pre-existing active show in the isolated DB copy so Auto-Live can start a new show
            conn.execute("UPDATE shows SET ended_at = '2026-01-01T00:00:00Z' WHERE started_at IS NOT NULL AND ended_at IS NULL")
            conn.execute("DELETE FROM shows WHERE id = ?", (sid,))
            conn.execute(
                "INSERT INTO shows (id, title, youtube_url, started_at, ended_at) VALUES (?, ?, '', NULL, NULL)",
                (sid, "My Unrelated Show"),
            )
            conn.commit()
        try:
            actions = cc_autolive.autolive.sync_from_streams(
                [
                    {
                        "video_id": "vidP2330001",
                        "title": "Random Stream Title",
                        "url": "https://www.youtube.com/watch?v=vidP2330001",
                        "live_status": "is_live",
                    }
                ],
                detail_fetcher=lambda _u: {},
            )
            started_ids = [ev["show_id"] for ev in actions.get("started", [])]
            self.assertTrue(started_ids)
            self.assertNotIn(sid, started_ids)
            with clipcutter.with_db() as conn:
                row = conn.execute("SELECT started_at, youtube_url FROM shows WHERE id = ?", (sid,)).fetchone()
                self.assertIsNone(row["started_at"])
                self.assertEqual(row["youtube_url"], "")
        finally:
            with clipcutter.with_db() as conn:
                conn.execute("DELETE FROM shows WHERE id = ? OR youtube_url LIKE ?", (sid, "%vidP2330001%"))
                conn.commit()

    # ---------- P2-36: Unreferenced upload pruning (>14d only, referenced kept) ----------
    def test_p2_36_prune_unreferenced_short_uploads_respects_references_and_age(self):
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td)
            uploads = cache / "uploads"
            uploads.mkdir()
            old_unref = uploads / "old_unref.mp4"
            old_ref = uploads / "old_ref.mp4"
            new_unref = uploads / "new_unref.mp4"
            for f in (old_unref, old_ref, new_unref):
                f.write_bytes(b"data")
            old_ts = time.time() - (20 * 86400)
            os.utime(old_unref, (old_ts, old_ts))
            os.utime(old_ref, (old_ts, old_ts))

            sid = "sh_p236_keep"
            with cc_shorts.with_db() as conn:
                conn.execute("DELETE FROM short_jobs WHERE id = ?", (sid,))
                conn.execute(
                    "INSERT INTO short_jobs (id, title, spec_json, created_at, updated_at) VALUES (?, 'Test', ?, ?, ?)",
                    (sid, json.dumps({"source_video": str(old_ref)}), time.time(), time.time()),
                )
                conn.commit()
            try:
                with mock.patch.object(cc_shorts, "SHORTS_CACHE_DIR", cache):
                    removed = cc_shorts.prune_unreferenced_short_uploads(max_age_days=14)
                self.assertEqual(removed, 1)
                self.assertFalse(old_unref.exists())
                self.assertTrue(old_ref.exists())
                self.assertTrue(new_unref.exists())
            finally:
                with cc_shorts.with_db() as conn:
                    conn.execute("DELETE FROM short_jobs WHERE id = ?", (sid,))
                    conn.commit()

    # ---------- P2-37: Glossary precision & HBM generations ----------
    def test_p2_37_glossary_no_false_english_rewrites_and_hbm_distinct(self):
        res = cc_glossary.apply_glossary_to_text("At the core we see growth in scale with HBM3, HBM3E, and HBM4.")
        txt = res[0] if isinstance(res, tuple) else str(res)
        self.assertIn("core we", txt.lower())
        self.assertIn("in scale", txt.lower())
        self.assertIn("HBM3", txt)
        self.assertIn("HBM3E", txt)
        self.assertIn("HBM4", txt)
        self.assertNotIn("CoreWeave", txt)
        self.assertNotIn("Nscale", txt)

    # ---------- P3-7 & P3-8: SRT time overflow & empty audio guard ----------
    def test_p3_7_roughcut_fmt_srt_time_no_60s_overflow(self):
        self.assertEqual(cc_roughcut._fmt_srt_time(59.9996), "00:01:00,000")
        self.assertEqual(cc_roughcut._fmt_srt_time(3599.9999), "01:00:00,000")

    def test_p3_8_empty_wav_raises_clean_runtime_error(self):
        with tempfile.TemporaryDirectory() as td:
            empty_wav = Path(td) / "empty.wav"
            with wave.open(str(empty_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(b"")
            with self.assertRaises(RuntimeError) as ctx:
                cc_roughcut.load_audio_and_energy(str(empty_wav))
            self.assertIn("audio", str(ctx.exception).lower())

    # ---------- P3-10: beatTimeline tight-pair drop never overlaps beat after next ----------
    def test_p3_10_beat_timeline_tight_pair_never_overlaps_following_beat(self):
        repo_root = Path(__file__).resolve().parent.parent
        js_script = """
        import { moveBeatWithSnap } from './frontend/src/lib/beatTimeline.js';
        const beats = [
          { id: 'b1', start: 0.0, end: 1.0 },
          { id: 'b2', start: 1.0, end: 2.0 },
          { id: 'b3', start: 2.0, end: 5.0 },
          { id: 'b4', start: 10.0, end: 12.0 },
        ];
        // Drop b4 (index 3) before b2 (index 1) between tight pair b1 (0..1) and b2 (1..2) where b3 starts at 2.0
        const out = moveBeatWithSnap(beats, 3, 1, 12.0);
        console.log(JSON.stringify(out));
        """
        r = subprocess.run(
            ["node", "--input-type=module", "-e", js_script],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual([b["id"] for b in out], ["b1", "b4", "b2", "b3"])
        self.assertLessEqual(out[2]["end"], out[3]["start"], f"b2.end ({out[2]['end']}) overlapped b3.start ({out[3]['start']})")

    # ---------- P3-11: Text Behind Head Resolve FCPXML track ----------
    def test_p3_11_fcpxml_includes_tbh_intro_below_captions(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            base = td_p / "base.mp4"
            tbh = td_p / "tbh.mp4"
            cap = td_p / "cap.mov"
            for f in (base, tbh, cap):
                f.write_bytes(b"0000")
            xml_p = cc_shorts.export_short_fcpxml(
                base_video_path=base,
                duration_sec=20.0,
                out_fcpxml=td_p / "out.fcpxml",
                v_tbh_mov=tbh,
                v_tbh_dur_sec=2.5,
                v3_captions_mov=cap,
            )
            root = ET.fromstring(Path(xml_p).read_text(encoding="utf-8"))
            clips = {c.attrib.get("name"): int(c.attrib.get("lane", "0")) for c in root.findall(".//asset-clip") if "lane" in c.attrib}
            self.assertIn("Text Behind Head Hook", clips)
            self.assertIn("WhisperX Kinetic Captions", clips)
            self.assertLess(clips["Text Behind Head Hook"], clips["WhisperX Kinetic Captions"])

    # ---------- P3-12 & P3-13: Bounded cache & shared reentrant transcription lock ----------
    def test_p3_12_energy_cache_bounded(self):
        clipcutter._rc_energy_cache.clear()
        for i in range(30):
            clipcutter._rc_cache_energy(f"job_{i}", None, -36.0)
        self.assertLessEqual(len(clipcutter._rc_energy_cache), 20)
        clipcutter._rc_energy_cache.clear()

    def test_p3_13_shared_reentrant_mlx_lock(self):
        self.assertIs(cc_roughcut._TRANSCRIBE_LOCK, cc_gpu_mem.MLX_WHISPER_LOCK)
        # Reentrant release from inside _TRANSCRIBE_LOCK must not deadlock
        with cc_roughcut._TRANSCRIBE_LOCK:
            self.assertTrue(cc_roughcut._TRANSCRIBE_LOCK.locked())
            cc_gpu_mem.release_mlx_whisper()
        self.assertFalse(cc_roughcut._TRANSCRIBE_LOCK.locked())

    # ---------- Unchecked module audit: Gemini API key sent in header, not URL ----------
    def test_unchecked_modules_gemini_key_in_header_not_url(self):
        captured_reqs = []

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({
                    "candidates": [{"content": {"parts": [{"text": json.dumps({"ok": True})}]}}]
                }).encode("utf-8")

        def fake_urlopen(req, timeout=60):
            captured_reqs.append(req)
            return FakeResp()

        with mock.patch.object(cc_title_lab.urllib.request, "urlopen", side_effect=fake_urlopen):
            cc_title_lab._call_gemini_json("hello", "AIzaSecretTestKey123")
        self.assertTrue(captured_reqs)
        req = captured_reqs[0]
        self.assertNotIn("AIzaSecretTestKey123", req.full_url)
        self.assertEqual(req.get_header("X-goog-api-key"), "AIzaSecretTestKey123")

        captured_post = {}
        with mock.patch.object(
            cc_llm_editor,
            "_http_post_json",
            side_effect=lambda url, body, headers=None, **kw: (
                captured_post.update(url=url, headers=headers or {}),
                {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]},
            )[1],
        ):
            cc_llm_editor._call_gemini("msg", "AIzaSecretTestKey456", "gemini-3.5-flash")
        self.assertNotIn("AIzaSecretTestKey456", captured_post["url"])
        self.assertEqual(captured_post["headers"].get("x-goog-api-key"), "AIzaSecretTestKey456")


if __name__ == "__main__":
    unittest.main()
