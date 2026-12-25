"""The timer on every job, full speed while one runs, and Short steps that run side by side."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cc_config
import cc_db
import cc_short_video as sv
import cc_work
import clipcutter as cc


def until(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class Fresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", self.dir / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.dir / "clipcutter.db"))
        cc_db.init_db()

    def sql(self, q, *args):
        with cc_db.with_db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
        return rows


class Timer(Fresh):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(cc_work, "LEAST_SEC", 0))

    def times(self):
        return [(r["name"], r["item"], r["ok"]) for r in self.sql("SELECT * FROM task_times ORDER BY id")]

    def test_keeps_the_name_item_and_result(self):
        with cc_work.work("Good job", "a1"):
            time.sleep(0.12)
        with self.assertRaises(ValueError):
            with cc_work.work("Raised", "a2"):
                raise ValueError("no")
        cc_work.timed("Handled its own error", cc_work.failed, "a3")()
        self.assertEqual(self.times(), [("Good job", "a1", 1), ("Raised", "a2", 0), ("Handled its own error", "a3", 0)])
        self.assertGreaterEqual(self.sql("SELECT seconds FROM task_times")[0]["seconds"], 0.1)

    def test_a_result_that_was_already_there_is_not_timed(self):
        with patch.object(cc_work, "LEAST_SEC", 0.5), patch.object(cc_work, "with_db") as db:
            with cc_work.work("Kept from last time"):
                pass
        db.assert_not_called()

    def test_a_failed_step_does_not_fail_the_job_around_it(self):
        with cc_work.work("Job"):
            with cc_work.work("Step"):
                cc_work.failed()
        self.assertEqual(self.times(), [("Step", "", 0), ("Job", "", 1)])

    def test_a_wrapped_job_gets_and_returns_the_same(self):
        self.assertEqual(cc_work.timed("Adds", lambda a, b=0: a + b)("x", b="y"), "xy")
        self.assertEqual(self.times(), [("Adds", "x", 1)])

    def test_a_time_that_cannot_be_saved_does_not_stop_the_job(self):
        with patch.object(cc_work, "with_db", side_effect=OSError("disk full")):
            with cc_work.work("Job"):
                done = True
        self.assertTrue(done)

    def test_the_real_reason_comes_through_after_a_step_that_worked(self):
        with self.assertRaisesRegex(KeyError, "the real reason"):
            with cc_work.work("Export"):
                with cc_work.work("Step"):
                    pass
                raise KeyError("the real reason")
        self.assertEqual(cc_work._mine.jobs, [])

    def test_failed_outside_a_job_is_harmless(self):
        cc_work.failed()


class FullSpeed(Fresh):
    def setUp(self):
        super().setUp()
        self.assertTrue(until(lambda: not cc_work._keeping))
        self.asked, self.live = [], False
        self.enterContext(patch.object(cc_work, "_ask", lambda: self.asked.append("on") or "token"))
        self.enterContext(patch.object(cc_work, "_stop_asking", lambda t: self.asked.append("off")))
        self.enterContext(patch.object(cc_work, "someone_live", lambda: self.live))
        self.enterContext(patch.object(cc_work, "CHECK_SEC", 0.02))
        self.enterContext(patch.object(cc_work, "START_SEC", 0.01))

    def ends_with(self, *what):
        self.assertTrue(until(lambda: self.asked == list(what)), self.asked)

    def test_asks_once_for_two_jobs_and_stops_after_the_last(self):
        with cc_work.work("One"):
            with cc_work.work("Two"):
                self.ends_with("on")
            time.sleep(0.1)
            self.assertEqual(self.asked, ["on"])
        self.ends_with("on", "off")
        self.assertTrue(until(lambda: not cc_work._keeping))

    def test_a_job_that_is_over_in_no_time_does_not_ask_or_look(self):
        with patch.object(cc_work, "START_SEC", 5), patch.object(cc_work, "someone_live") as look:
            with cc_work.work("Blink"):
                pass
            self.assertTrue(until(lambda: not cc_work._keeping, 1))
        self.assertEqual((self.asked, look.call_count), ([], 0))

    def test_never_during_a_show(self):
        self.live = True
        with cc_work.work("Job"):
            time.sleep(0.15)
            self.assertEqual(self.asked, [])
            self.live = False
            self.ends_with("on")
            self.live = True
            self.ends_with("on", "off")
        time.sleep(0.05)
        self.assertEqual(self.asked, ["on", "off"])

    def test_not_when_it_cannot_tell_if_he_is_live(self):
        with patch.object(cc_work, "someone_live", side_effect=OSError("busy")):
            with cc_work.work("Job"):
                time.sleep(0.1)
        self.assertEqual(self.asked, [])

    def test_a_watcher_that_never_starts_costs_neither_this_job_nor_the_next(self):
        for thread in (patch.object(cc_work.threading, "Thread"), patch.object(cc_work.threading, "Thread", side_effect=RuntimeError("can't start new thread"))):
            with thread, cc_work.work("Job"):
                pass
        with cc_work.work("Next"):
            self.ends_with("on")
        self.ends_with("on", "off")

    def test_the_job_runs_when_macos_cannot_be_asked(self):
        with patch.object(cc_work, "_ask", side_effect=ImportError("Foundation")):
            with cc_work.work("Job"):
                time.sleep(0.05)
        self.assertTrue(until(lambda: not cc_work._keeping))

    def test_a_show_that_started_and_has_not_ended(self):
        real = cc.autocut_eng.AutoCutter.someone_live
        self.assertFalse(real())
        self.sql("INSERT INTO shows (id, title, started_at) VALUES ('s1', 'Morning', '2026-12-25T07:30:00')")
        self.assertTrue(real())
        self.sql("UPDATE shows SET ended_at = '2026-12-25T08:30:00'")
        self.assertFalse(real())


class LastLook(Fresh):
    def job(self, jid, created, plan):
        self.sql("INSERT INTO roughcut_jobs (id, video_path, video_filename, created_at, motion_json) VALUES (?, '/x.mp4', 'x.mp4', ?, ?)", jid, created, plan)

    def look(self, jid):
        cc._start_with_last_look(jid)
        return json.loads(self.sql("SELECT motion_json FROM roughcut_jobs WHERE id = ?", jid)[0]["motion_json"] or "{}")

    def test_a_new_video_starts_on_the_look_of_the_one_before(self):
        self.job("a", "2026-12-01", '{"color_look": "look1"}')
        self.job("b", "2026-12-02", '{"color_look": "look2", "cues": [1]}')
        self.job("c", "2026-12-03", "")
        self.job("d", "2026-12-04", "")
        self.assertEqual(self.look("d"), {"color_look": "look2"})

    def test_raw_is_not_carried_over_and_a_choice_already_made_stays(self):
        self.job("a", "2026-12-01", '{"color_look": "look2"}')
        self.job("b", "2026-12-02", '{"color_look": "raw"}')
        self.job("c", "2026-12-03", '{"cues": [7]}')
        self.assertEqual(self.look("c"), {"cues": [7], "color_look": "look2"})
        self.assertEqual(self.look("b"), {"color_look": "raw"})

    def test_the_first_video_and_a_broken_plan_change_nothing(self):
        self.job("a", "2026-12-01", "")
        self.assertEqual(self.look("a"), {})
        self.job("b", "2026-12-02", "{broken")
        self.job("c", "2026-12-03", "")
        self.assertEqual(self.look("c"), {})
        self.job("d", "2026-11-30", '{"color_look": "look2"}')
        self.assertEqual(self.look("c"), {"color_look": "look2"})
        with patch.object(cc, "_roughcut_update", side_effect=OSError("busy")):
            cc._start_with_last_look("a")  # logged, not raised


class SideBySide(unittest.TestCase):
    def test_both_results(self):
        self.assertEqual(sv.side_by_side(lambda: "cards", lambda: "cutout", threading.Event()), ("cards", "cutout"))

    def test_a_failed_graphic_stops_the_cutout_and_is_the_reason_given(self):
        stop = threading.Event()

        def cards():
            raise RuntimeError("graphic 3 failed")

        def cutout():
            self.assertTrue(stop.wait(5))
            raise sv.Stopped("stopped")

        with self.assertRaisesRegex(RuntimeError, "graphic 3 failed"):
            sv.side_by_side(cards, cutout, stop)
        with self.assertRaisesRegex(RuntimeError, "graphic 3 failed"):  # the cutout was already finished
            sv.side_by_side(cards, lambda: "cutout", threading.Event())

    def test_a_failed_cutout_stops_the_graphics_before_it_returns(self):
        stop, over = threading.Event(), []

        def cards():
            self.assertTrue(stop.wait(5))
            over.append(1)
            raise sv.Stopped("stopped")

        def cutout():
            raise RuntimeError("no memory")

        with self.assertRaisesRegex(RuntimeError, "no memory"):
            sv.side_by_side(cards, cutout, stop)
        self.assertEqual(over, [1])

    def test_no_graphic_is_started_after_a_stop(self):
        stop, made = threading.Event(), []

        class Worker:
            def __init__(self, *a, **k): pass
            def start(self, timeout): return True
            def close(self): made.append("closed")

            def render_clip(self, payload, timeout):
                Path(payload["outputLocation"]).write_bytes(b"x")
                made.append(payload["id"])
                stop.set()
                return "ok", ""

        import cc_motion as mot
        with tempfile.TemporaryDirectory() as d, patch.object(mot, "_PersistentRemotionWorker", Worker), \
                patch.object(mot, "_build_remotion_runtime", return_value=([], {})), patch.object(mot, "_build_node_batch_cmd", return_value=["x"]), \
                patch.object(mot, "find_motion_engine_dir", return_value=Path(d)), patch.object(sv, "_short_remotion_src_fingerprint", return_value="v"), \
                patch.object(sv, "_get_cached_short_remotion_bundle", return_value=Path(d)):
            jobs = [{"id": i, "template": "short_stat_punch", "duration_sec": 2, "props": {"value": i}} for i in ("one", "two")]
            with self.assertRaises(sv.Stopped):
                sv.render_short_remotion_clips(jobs, Path(d) / "out", stop=stop)
        self.assertEqual(made, ["one", "closed"])


class Threads(unittest.TestCase):
    def names(self):
        return [t.name for t in threading.enumerate() if t.name in ("frames-in", "frames-out")]

    def test_reads_everything_in_order(self):
        self.assertEqual(list(sv._read_ahead(iter(range(100)), 3)), list(range(100)))
        self.assertEqual(self.names(), [])

    def test_a_reading_error_comes_after_the_good_frames(self):
        def items():
            yield 1
            raise OSError("disk")

        got = []
        with self.assertRaisesRegex(OSError, "disk"):
            for x in sv._read_ahead(items()):
                got.append(x)
        self.assertEqual((got, self.names()), ([1], []))

    def test_stopping_early_ends_the_reader(self):
        frames = sv._read_ahead(iter(range(10_000)), 2)
        self.assertEqual(next(frames), 0)
        frames.close()
        self.assertEqual(self.names(), [])

    def test_saves_in_order_and_reports_an_error(self):
        out = []
        w = sv._WriteBehind(out.append, 2)
        for i in range(50):
            w.put(i)
        w.close()
        self.assertEqual(out, list(range(50)))

        def broken(_):
            raise BrokenPipeError("ffmpeg went away")

        w = sv._WriteBehind(broken, 1)
        with self.assertRaises(BrokenPipeError):
            for i in range(50):
                w.put(i)
                time.sleep(0.001)
        w.close(check=False)
        w = sv._WriteBehind(broken)
        w.put(1)
        with self.assertRaises(BrokenPipeError):
            w.close()
        self.assertEqual(self.names(), [])


class Cutout(unittest.TestCase):
    """The cutout loop with a stand-in for the AI, so only the reading and saving are tested."""

    def setUp(self):
        import torch

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.src = self.dir / "src.mp4"
        sv.subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30:d=2", "-pix_fmt", "yuv420p", str(self.src)], check=True)
        self.seen = []

        def model(src, r1, r2, r3, r4, ds):
            n = 0 if r1 is None else int(r1) + 1  # what one frame hands to the next
            self.seen.append(n)
            return src, torch.ones_like(src[:, :1]), torch.tensor(n), r2, r3, r4

        self.enterContext(patch.object(sv, "_get_rvm_mps_model", return_value=(model, "cpu")))

    def test_every_frame_once_and_in_order(self):
        meta = sv.matte_presenter_video(self.src, self.dir / "out.mov", target_h=360)
        self.assertEqual((meta["frames"], self.seen), (60, list(range(60))))
        info = sv._probe_media(self.dir / "out.mov")
        self.assertAlmostEqual(info["duration"], 2.0, delta=0.05)

    def test_a_stop_ends_it_and_leaves_nothing_running(self):
        stop = threading.Event()
        stop.set()
        with patch.object(sv.subprocess, "Popen", wraps=sv.subprocess.Popen) as started:
            with self.assertRaises(sv.Stopped):
                sv.matte_presenter_video(self.src, self.dir / "out.mov", target_h=360, stop=stop)
        self.assertTrue(started.called)
        self.assertEqual([t.name for t in threading.enumerate() if t.name in ("frames-in", "frames-out")], [])


if __name__ == "__main__":
    unittest.main()
