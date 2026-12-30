"""Regression tests for the December 2026 audit: data loss, API contract and polling."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cc_config
import cc_db
import cc_glossary as glossary
import cc_roughcut as rc
import cc_shorts as sh
import cc_shorts_director as sdir
import cc_whatsapp as wa
import clipcutter as cc


class IsolatedDb(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target, attr, value in (
            (cc_db, "DB_PATH", self.root / "t.db"),
            (cc_db, "OUTPUT_DIR", self.root / "out"),
            (cc, "APP_DIR", self.root),
            (sh, "SHORTS_CACHE_DIR", self.root / "shorts_cache"),
            (sh, "SHORTS_OUT_DIR", self.root / "shorts_out"),
        ):
            p = patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(cc.app.config, TESTING=True)
        p.start()
        self.addCleanup(p.stop)
        cc_db.init_db()
        self.client = cc.app.test_client()


class ShortSpecPatch(IsolatedDb):
    def _job(self):
        return sh.create_short_job(source_kind="file", spec={
            "source_video": "/tmp/a.mp4", "segments": [{"start": 1, "end": 9}],
            "words": [{"word": "hi", "start": 0, "end": 1}], "beats": [{"id": "b1"}], "caption_y": 1300,
        })["id"]

    def test_partial_spec_put_keeps_segments_words_and_beats(self):
        sid = self._job()
        r = self.client.put(f"/api/shorts/jobs/{sid}", json={
            "layout": "floating_card", "spec": {"caption_style": "bold_pop", "caption_y": 1200},
        })
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        job = sh.get_short_job(sid)
        spec = job["spec"]
        self.assertEqual(spec["segments"], [{"start": 1, "end": 9}])
        self.assertEqual(spec["words"][0]["word"], "hi")
        self.assertEqual(spec["beats"], [{"id": "b1"}])
        self.assertEqual((spec["caption_y"], spec["caption_style"]), (1200, "bold_pop"))
        self.assertEqual((job["layout"], spec["layout"]), ("floating_card", "floating_card"))

    def test_non_object_spec_is_rejected(self):
        sid = self._job()
        self.assertEqual(self.client.put(f"/api/shorts/jobs/{sid}", json={"spec": []}).status_code, 400)
        self.assertTrue(sh.get_short_job(sid)["spec"]["segments"])

    def test_concurrent_patches_to_different_keys_all_survive(self):
        sid = self._job()
        ts = [threading.Thread(target=sh.patch_short_job_spec, args=(sid, {f"k{i}": i})) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        spec = sh.get_short_job(sid)["spec"]
        self.assertEqual([spec.get(f"k{i}") for i in range(12)], list(range(12)))

    def test_edit_made_while_ai_director_runs_is_kept(self):
        sid = self._job()

        def slow_llm(_prompt, _plan_only=False):
            sh.patch_short_job_spec(sid, {"caption_y": 1111})  # the user drags captions meanwhile
            return None, ""

        with patch.object(sdir, "_call_director_llm", slow_llm), \
                patch.object(sdir, "_load_source_words_and_kept_spans", return_value=([], [])):
            sdir.direct_short_job(sid)
        spec = sh.get_short_job(sid)["spec"]
        self.assertEqual(spec["caption_y"], 1111)
        self.assertIn("producer_brief", spec)


class ConfigSafety(unittest.TestCase):
    def test_damaged_config_is_kept_before_overwrite(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cc_config, "CONFIG_PATH", Path(d) / "config.json"):
            damaged = '{"title_lab_gemini_api_key": "dummy-value", '
            cc_config.CONFIG_PATH.write_text(damaged)
            cc_config.save_config(cc_config.load_config())
            kept = list(Path(d).glob("config.corrupt-*.json"))
            self.assertEqual([k.read_text() for k in kept], [damaged])
            self.assertEqual(kept[0].stat().st_mode & 0o777, 0o600)
            json.loads(cc_config.CONFIG_PATH.read_text())

    def test_concurrent_writers_do_not_lose_each_others_keys(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cc_config, "CONFIG_PATH", Path(d) / "config.json"):
            cc_config.save_config(cc_config.load_config())

            @cc_config.config_transaction
            def write(i):
                cfg = cc_config.load_config()
                time.sleep(0.005)
                cfg[f"probe_{i}"] = i
                cc_config.save_config(cfg)

            ts = [threading.Thread(target=write, args=(i,)) for i in range(10)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            cfg = cc_config.load_config()
            self.assertEqual([cfg.get(f"probe_{i}") for i in range(10)], list(range(10)))


class ClipFiles(IsolatedDb):
    def test_only_redownloadable_stubs_may_be_deleted(self):
        self.assertTrue(cc._raw_is_redownloadable_stub("x.mp4", "no audio stream", True))
        self.assertFalse(cc._raw_is_redownloadable_stub("x.mp4", "no audio stream", False))
        self.assertFalse(cc._raw_is_redownloadable_stub("x.mp4", "probe error (timed out)", True))

    def test_export_name_owned_by_another_clip_is_not_reused(self):
        path = self.root / "01_NVDA.mp4"
        with cc_db.with_db() as conn:
            conn.execute("INSERT INTO sessions (id, youtube_url) VALUES ('s1', '')")
            conn.execute("INSERT INTO clips (id, session_id, export_file) VALUES ('aaaaaaaa', 's1', ?)", (str(path),))
            conn.commit()
            self.assertEqual(cc._claim_export_path(conn, "aaaaaaaa", path), path)
            self.assertEqual(cc._claim_export_path(conn, "bbbbbbbb", path).name, "01_NVDA_bbbbbb.mp4")


class ScriptsAndPreVet(IsolatedDb):
    def test_script_save_never_targets_the_attached_document(self):
        folder = self.root / "proj"
        (folder / "02_Script").mkdir(parents=True)
        doc = self.root / "My Script.docx"
        own = folder / "02_Script" / "NVDA.txt"
        outside = self.root / "notes.txt"
        self.assertEqual(cc._managed_script_path(str(own), folder, "NVDA"), own)
        for attached in (doc, outside):
            out = cc._managed_script_path(str(attached), folder, "NVDA")
            self.assertNotEqual(out, attached)
            self.assertEqual(out.parent, folder / "02_Script")

    def test_silence_slider_keeps_prevet_choices(self):
        old = {"dead_spaces": [{"start": 10, "end": 12, "action": "keep"}, {"start": 20, "end": 22, "action": "cut"}],
               "take_clusters": [{"id": "t1", "chosen": 2}]}
        new = {"dead_spaces": [{"start": 10.1, "end": 11.9, "action": "cut"}, {"start": 40, "end": 41, "action": "cut"}],
               "take_clusters": [{"id": "t1", "chosen": 0}]}
        out = cc._rc_carry_prevet_decisions(old, new)
        self.assertEqual([s["action"] for s in out["dead_spaces"]], ["keep", "cut"])
        self.assertEqual(out["take_clusters"][0]["chosen"], 2)


class CustomGraphicToRoughCut(IsolatedDb):
    def test_send_to_roughcut_adds_a_rendered_cue(self):
        clip = self.root / "g.mov"
        clip.write_bytes(b"x" * 2048)
        item = {"id": "i1", "path": str(clip), "template": "big_number", "duration_sec": 5, "props": {"value": "10%"}}
        with cc_db.with_db() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(roughcut_jobs)")}
            row = {"id": "rc1", "video_path": "/tmp/v.mp4", "video_filename": "v.mp4", "status": "ready",
                   "analysis_json": '{"units": []}', "visuals_json": "{}"}
            row = {k: v for k, v in row.items() if k in cols}
            conn.execute(f"INSERT INTO roughcut_jobs ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
            conn.commit()
        with patch.object(cc, "_load_custom_motion_history", return_value=[item]):
            r = self.client.post("/api/motion/custom/send-to-roughcut",
                                 json={"job_id": "rc1", "item_id": "i1", "start_sec": 3})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        with cc_db.with_db() as conn:
            stored = dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id='rc1'").fetchone())
        self.assertIn("big_number", json.dumps(stored))
        self.assertTrue(list((self.root / "roughcut" / "rc1" / "motion").iterdir()))


class ApiErrors(IsolatedDb):
    def test_unhandled_api_error_is_json(self):
        with patch.dict(cc.app.config, TESTING=False, PROPAGATE_EXCEPTIONS=False), \
                patch.object(sh, "get_short_job", side_effect=RuntimeError("boom")):
            r = self.client.get("/api/shorts/jobs/x", base_url="http://127.0.0.1:5557")
        self.assertEqual(r.status_code, 500)
        self.assertTrue(r.get_json()["error"])

    def test_running_background_task_is_never_evicted(self):
        gate = threading.Event()
        with patch.object(cc, "_bg_tasks", {}), cc.app.app_context():
            tid = cc._start_bg_task("t", "slow", lambda _t: gate.wait(20)).get_json()["task_id"]
            cc._bg_tasks[tid]["started_at"] = 0
            for i in range(150):
                cc._bg_tasks[f"d{i}"] = {"status": "done", "started_at": i}
            cc._start_bg_task("t", "quick", lambda _t: {"ok": True})
            self.assertIn(tid, cc._bg_tasks)
            gate.set()


class StreamPolling(unittest.TestCase):
    def test_reconnecting_whatsapp_does_not_speed_up_youtube_scans(self):
        """The bridge is retried every 5s; YouTube must still be scanned on its own interval."""
        waits, scans, clock = [], [], [1000.0]

        class Stop(Exception):
            pass

        class Event:
            def wait(self, timeout=None):
                waits.append(timeout)
                clock[0] += timeout
                if len(waits) >= 20:
                    raise Stop
                return False

            def clear(self):
                pass

        captured = {}

        class FakeThread:
            def __init__(self, target=None, **_):
                captured["loop"] = target

            def start(self):
                pass

        mgr = object.__new__(wa.WhatsAppNotifier)
        mgr._lock, mgr._wake_event, mgr._upcoming_streams = threading.RLock(), Event(), []
        mgr._watcher_started = False
        mgr._has_saved_creds = lambda: True
        mgr.ensure_bridge_running = lambda: (True, "")
        mgr._is_bridge_alive_unlocked = lambda: True
        mgr._bridge_request = lambda *a, **k: {"state": "connecting"}
        mgr.check_and_notify = lambda **k: scans.append(clock[0])
        with patch.object(wa.threading, "Thread", FakeThread):
            mgr.start_background_watcher()
        with patch.object(wa, "get_saved_settings", return_value={"enabled": True, "group_jid": "g", "poll_interval_min": 5}), \
                patch.object(wa.autolive_eng, "get_saved_settings", return_value={"enabled": True}), \
                patch.object(wa.autolive_eng, "compute_next_poll_seconds", return_value=300), \
                patch.object(wa.autolive_eng.autolive, "has_active_live_show", return_value=False), \
                patch.object(wa.time, "sleep"), patch.object(wa.time, "monotonic", lambda: clock[0]):
            with self.assertRaises(Stop):
                captured["loop"]()
        self.assertTrue(all(w <= 5 for w in waits))
        self.assertEqual(len(scans), 1)


class Glossary(unittest.TestCase):
    @staticmethod
    def _w(*toks):
        return [{"word": t, "start": i * 0.2, "end": i * 0.2 + 0.15} for i, t in enumerate(toks)]

    def test_numbers_join_only_as_thousands_groups(self):
        join = lambda *t: [w["word"] for w in glossary.merge_split_financial_tokens(self._w(*t))[0]]
        self.assertEqual(join("$100,", "000"), ["$100,000"])
        self.assertEqual(join("1,250,", "000"), ["1,250,000"])
        self.assertEqual(join("2025,", "300"), ["2025,", "300"])

    def test_terms_do_not_match_across_a_sentence_end(self):
        entries = [{"canonical": "ClickHouse", "aliases": ["click house"]}]
        words = lambda *t: [w["word"] for w in glossary.apply_glossary_to_words(self._w(*t), entries=entries)[0]]
        self.assertEqual(words("click", "house."), ["ClickHouse."])
        self.assertEqual(words("click.", "House"), ["click.", "House"])

    def test_other_vendors_keys_are_not_sent_to_google(self):
        cfg = {"motion_director_provider": "openai", "motion_director_api_key": "other-vendor",
               "llm_editor_provider": "gemini", "llm_editor_api_key": "gem"}
        with patch.object(glossary, "load_config", return_value=cfg), patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertEqual(glossary._resolve_glossary_gemini_creds()[0], "gem")


class TranscriptCache(unittest.TestCase):
    def test_replaced_video_does_not_reuse_old_words(self):
        with tempfile.TemporaryDirectory() as d:
            media, cache = Path(d) / "v.mp4", Path(d) / "v.words.json"
            media.write_bytes(b"a" * 100)
            sh._save_words_cache(media, cache, [{"word": "old"}], "mlx")
            self.assertEqual(sh._load_words_cache(media, cache)[0], [{"word": "old"}])
            media.write_bytes(b"b" * 200)
            self.assertEqual(sh._load_words_cache(media, cache)[0], [])

    def test_caption_remap_drops_the_segments_the_stitcher_drops(self):
        words = [{"word": "a", "start": 1.0, "end": 1.1}, {"word": "b", "start": 5.0, "end": 5.4}]
        out = sh.remap_words_for_segments(words, [{"start": 1.0, "end": 1.12}, {"start": 5.0, "end": 6.0}])
        self.assertEqual([(w["word"], w["start"]) for w in out], [("b", 0.0)])


class CacheInUse(IsolatedDb):
    def test_prune_leaves_a_short_that_is_still_being_used(self):
        for i in range(5):
            d = sh.SHORTS_CACHE_DIR / f"sh_{i}"
            d.mkdir(parents=True)
            (d / "f").write_bytes(b"x")
            os.utime(d, (i + 1, i + 1))
        with patch.dict(sh._CACHE_USERS, {"sh_0": 1}, clear=True):
            sh.prune_shorts_cache(max_dirs=2, keep_id="sh_4")
        self.assertEqual({p.name for p in sh.SHORTS_CACHE_DIR.iterdir()}, {"sh_0", "sh_3", "sh_4"})


class PipCentering(unittest.TestCase):
    def test_detected_face_moves_the_frame(self):
        import cc_face

        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            pos = {}
            for cx in (0.35, 0.65):
                with patch.object(cc_face, "probe_video_speaker_face", return_value={"detected": True, "cx": cx, "cy": 0.41}):
                    pos[cx] = rc.compute_pip_fcpxml_transform(f.name)[0]
        self.assertGreater(pos[0.35], pos[0.65])


class LegacyPageEscaping(unittest.TestCase):
    def test_quotes_are_escaped_for_attributes(self):
        import re
        import shutil
        import subprocess

        if not shutil.which("node"):
            self.skipTest("Node missing")
        page = (Path(cc.__file__).with_name("index.html")).read_text(encoding="utf-8")
        fns = "".join(re.search(rf"^function {n}\(s\) {{.*?^}}\n", page, re.S | re.M).group(0) for n in ("esc", "escJs"))
        js = (
            "const document={createElement:()=>({set textContent(v){this.innerHTML=String(v)"
            ".replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}})};" + fns +
            r"""const bad = `x" onerror="a'b\\');evil('`;
            if (/["']/.test(esc(bad)) || /["']/.test(escJs(bad))) process.exit(1);
            const decoded = escJs(bad).replace(/&#39;/g,"'").replace(/&quot;/g,'"').replace(/&amp;/g,'&');
            let got; const f = v => { got = v }, evil = () => process.exit(2);
            eval(`f('${decoded}')`);
            if (got !== bad) process.exit(3);"""
        )
        self.assertEqual(subprocess.run(["node", "-e", js]).returncode, 0)


class ShortSaveQueue(unittest.TestCase):
    def test_queued_edits_to_different_spec_keys_are_merged(self):
        import shutil
        import subprocess

        if not shutil.which("node"):
            self.skipTest("Node missing")
        src = (Path(cc.__file__).parent / "frontend/src/lib/shortSaves.js").read_text(encoding="utf-8")
        js = src + """
        const sent = []; let fail = true
        const s = createShortSaves(async (id, f) => { if (fail) throw new Error('x'); sent.push(f) }, () => {})
        s.save('a', { spec: { caption_y: 1 }, title: 't' }, 1000)
        s.save('a', { spec: { beats: [1] } }, 1000)
        await s.flush('a'); fail = false
        s.save('a', { spec: { caption_y: 2 } }, 1000)
        await s.flush('a')
        console.log(JSON.stringify(sent))"""
        out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout or "null"), [{"spec": {"caption_y": 2, "beats": [1]}, "title": "t"}], out.stderr)


class SuggestedSlotGraphic(unittest.TestCase):
    def test_slot_graphic_uses_the_spoken_figure_or_quotes_the_line(self):
        import shutil
        import subprocess

        if not shutil.which("node"):
            self.skipTest("Node missing")
        src = (Path(cc.__file__).parent / "frontend/src/lib/slotGraphic.js").read_text(encoding="utf-8")
        cases = ["revenue of $1.53 billion", "margins hit 40%", "in 2026 the 10-Q said", "up 12x since", "sold 1,250 units"]
        js = src + f"""
        console.log(JSON.stringify({json.dumps(cases)}.map((t) => {{
          const g = slotToGraphic({{ trigger_phrase: t, title: 'Proof' }}, 'SOFI')
          return [g.template, `${{g.props.prefix ?? ''}}${{g.props.statNumber ?? ''}}${{g.props.suffix ?? ''}}`]
        }})))"""
        out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True)
        stat = "short_stat_punch"
        self.assertEqual(json.loads(out.stdout or "null"), [
            [stat, "$1.53B"], [stat, "40%"], ["short_quote_card", ""], [stat, "12x"], [stat, "1250"]], out.stderr)


if __name__ == "__main__":
    unittest.main()
