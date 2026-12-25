"""The color look he didn't pick is made too, waits in ClipCutter's own folder, and is there at once when he switches."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cc_color as col
import cc_work


class BothLooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.spares = Path(tmp.name) / "videos", Path(tmp.name) / "spare"
        self.dir.mkdir()
        self.made, self.go, self.config = [], threading.Event(), {}
        self.go.set()
        for p in (mock.patch.object(col, "SPARE_DIR", self.spares), mock.patch.object(col, "SPARE_CHECK_SEC", 0.01), mock.patch.object(col, "_run_ffmpeg_with_progress", self.encode), mock.patch.object(col, "_probe_duration_sec", return_value=60),
                  mock.patch.object(col, "_from_zero", return_value=""), mock.patch.object(col, "load_config", side_effect=lambda: self.config), mock.patch.dict(col._PREBAKE_BY_SRC, {}, clear=True),
                  mock.patch.object(col.shutil, "disk_usage", side_effect=lambda p: mock.Mock(free=self.free)), mock.patch.object(col.cc_work, "someone_live", side_effect=lambda: self.live)):
            p.start()
            self.addCleanup(p.stop)
        self.free, self.live = 10 ** 12, False

    def encode(self, cmd, total, key, lid, progress_cb=None, cancel_event=None, low_priority=False):
        self.made.append((lid, low_priority))
        while not self.go.wait(0.01):
            if cancel_event and cancel_event.is_set():
                return -2, ""
        Path(cmd[-1]).write_bytes(lid.encode() * 20000)
        return 0, ""

    def video(self, name="a"):
        p = self.dir / f"{name}.mp4"
        p.write_bytes(name.encode())
        return p

    def until(self, check):
        for _ in range(400):
            if check():
                return
            time.sleep(0.01)
        self.fail("never happened")

    def rest(self, src):
        state = col._PREBAKE_BY_SRC.get(str(src.resolve()))
        if state:
            state["thread"].join(5)

    def names(self, folder):
        return sorted(p.name.rsplit("_", 1)[0] for p in folder.glob("*.mp4")) if folder.is_dir() else []

    def test_the_other_look_is_made_and_moves_in_when_he_picks_it(self):
        src = self.video()
        col.start_background_prebake(src, "look2")
        self.rest(src)
        self.assertEqual(self.made, [("look2", True), ("look1", True)])
        self.assertEqual((self.names(self.dir), self.names(self.spares)), (["a.mp4", "a_look2"], ["a_look1"]))
        self.assertTrue(col.start_background_prebake(src, "look1")["cached"])
        out = Path(col.render_graded_video_if_needed(src, "look1"))
        self.rest(src)
        self.assertEqual((out.parent, out.read_bytes()[:5], len(self.made)), (self.dir, b"look1", 2), "nothing is made twice")
        self.assertEqual(self.names(self.spares), [])

    def test_an_export_waits_for_the_one_being_made(self):
        src = self.video()
        col.start_background_prebake(src, "look2")
        self.rest(src)
        for p in self.spares.glob("*"):
            p.unlink()
        self.go.clear()
        col.start_background_prebake(src, "look2")
        self.until(lambda: len(self.made) == 3)
        self.assertEqual(col.start_background_prebake(src, "look1")["status"], "running")
        got = []
        t = threading.Thread(target=lambda: got.append(col.render_graded_video_if_needed(src, "look1", progress_cb=lambda *a: None)))
        t.start()
        self.go.set()
        t.join(5)
        self.assertEqual((Path(got[0]).parent, len(self.made)), (self.dir, 3))

    def test_switching_while_the_first_is_made_stops_it(self):
        src = self.video()
        self.go.clear()
        col.start_background_prebake(src, "look2")
        self.until(lambda: self.made)
        first = col._PREBAKE_BY_SRC[str(src.resolve())]
        col.start_background_prebake(src, "look1")
        self.assertTrue(first["cancel_event"].is_set())
        self.go.set()
        self.rest(src)
        self.assertIn("a_look1", self.names(self.dir))

    def test_only_the_newest_video_keeps_a_spare_and_nothing_of_his_is_touched(self):
        for name in ("a", "b"):
            src = self.video(name)
            col.start_background_prebake(src, "look2")
            self.rest(src)
        self.assertEqual(self.names(self.spares), ["b_look1"])
        self.assertEqual(self.names(self.dir), sorted(["a.mp4", "a_look2", "b.mp4", "b_look2"]))

    def test_not_when_switched_off_or_short_of_room(self):
        for change in ({"config": {"both_color_looks": False}}, {"free": col.SPARE_ROOM}):
            with self.subTest(change), mock.patch.multiple(self, **change):
                src = self.video("-".join(change))
                col.start_background_prebake(src, "look2")
                self.rest(src)
                self.assertEqual(self.names(self.spares), [])
        self.assertEqual({lid for lid, _ in self.made}, {"look2"})

    def test_it_waits_for_a_stream_and_for_graphics_and_then_goes_on(self):
        src, self.live = self.video(), True
        col.start_background_prebake(src, "look2")
        self.until(lambda: "a_look2" in self.names(self.dir))
        time.sleep(0.1)
        self.assertEqual(self.made, [("look2", True)])
        self.go.clear()
        self.live = False
        self.until(lambda: len(self.made) == 2)
        with cc_work.work("Graphics render"):
            self.go.wait(0.1)
            self.go.set()
            self.assertEqual(self.names(self.spares), [], "stopped, he is waiting for his graphics")
            time.sleep(0.1)
            self.assertEqual(len(self.made), 2)
        self.rest(src)
        self.assertEqual((len(self.made), self.names(self.spares)), (3, ["a_look1"]))

    def test_an_export_does_not_stop_the_look_it_waits_for(self):
        src = self.video()
        self.go.clear()
        col.start_background_prebake(src, "look2")
        self.go.set()
        self.until(lambda: len(self.made) == 2)
        with cc_work.work("Export to DaVinci"):
            self.assertTrue(Path(col.render_graded_video_if_needed(src, "look1")).is_file())
        self.assertEqual(len(self.made), 2)

    def test_switching_it_off_removes_the_unused_one(self):
        for on in (True, False):
            self.config = {"both_color_looks": on}
            src = self.video("a" if on else "b")
            col.start_background_prebake(src, "look2")
            self.rest(src)
            self.assertEqual(self.names(self.spares), ["a_look1"] if on else [])
        self.assertEqual(self.names(self.dir), ["a.mp4", "a_look2", "b.mp4", "b_look2"])

    def test_raw_stops_everything(self):
        src = self.video()
        self.go.clear()
        col.start_background_prebake(src, "look2")
        state = col._PREBAKE_BY_SRC[str(src.resolve())]
        col.start_background_prebake(src, "raw")
        state["thread"].join(5)
        self.go.set()
        self.assertEqual((self.names(self.spares), self.names(self.dir)), ([], ["a.mp4"]))


if __name__ == "__main__":
    unittest.main()
