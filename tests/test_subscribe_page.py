"""The subscribe page: finding the line, following the cuts, and making room for it."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cc_motion as mot
import cc_subscribe as sub


def unit(uid, text, start, step=0.4, keep=True):
    words = [{"word": w, "start": round(start + i * step, 3), "end": round(start + (i + 1) * step, 3)} for i, w in enumerate(text.split())]
    return {"uid": uid, "text": text, "start": start, "end": words[-1]["end"], "keep": keep, "words": words}


class SubscribePage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        for n in ("sample.mp4", "face.png", *(f"{i}.jpg" for i in range(6))):
            (d / n).write_bytes(b"x")
        (d / "videos.json").write_text(json.dumps([{"image": f"{i}.jpg", "title": "t", "views": "v"} for i in range(6)]))
        p = mock.patch.object(sub, "PAGE_DIR", d)
        p.start()
        self.addCleanup(p.stop)
        self.units = [
            unit(1, "Okay let's get into the content but first if you're not already subscribed", 10.0),
            unit(2, "I cover this so make sure you subscribe and hit the notification bell.", 16.0),
            unit(3, "Iridium had nearly three million billable subscribers.", 22.0),
        ]

    def test_it_follows_the_last_subscribe_before_the_bell(self):
        spot = sub.find(self.units)
        self.assertEqual((spot["sub_sec"], spot["bell_sec"]), (18.8, 20.8))

    def test_no_ask_no_page(self):
        self.assertIsNone(sub.find([self.units[0], self.units[2]]))
        self.assertIsNone(sub.find([self.units[2], unit(4, "That rings a bell", 25.0)]))
        self.assertEqual(sub.apply({}, [self.units[2]], {})["placements"], [])

    def test_a_cut_ask_is_not_used(self):
        self.units[1]["keep"] = False
        self.assertIsNone(sub.find(self.units))

    def test_hiding_it_sticks_and_settings_turn_it_off(self):
        vis = sub.apply({"placements": [{"id": "x", "kind": "slide", "start_uid": 1, "start_sec": 1.0}]}, self.units, {})
        page = next(p for p in vis["placements"] if p["kind"] == sub.KIND)
        self.assertTrue(page["enabled"])
        page["enabled"] = False
        sub.apply(vis, self.units, {})
        sub.apply(vis, self.units[:1], {})
        sub.apply(vis, self.units, {})
        self.assertEqual([p["enabled"] for p in vis["placements"] if p["kind"] == sub.KIND], [False])
        self.assertEqual([p["id"] for p in sub.apply({"placements": [{"id": "x", "kind": "slide"}]}, self.units, {"subscribe_page": False})["placements"]], ["x"])

    def test_without_its_pictures_it_is_left_out(self):
        (sub.PAGE_DIR / "face.png").unlink()
        self.assertEqual(sub.apply({}, self.units, {})["placements"], [])

    def test_graphics_are_planned_around_it(self):
        vis = sub.apply({}, self.units, {})
        windows = mot.build_hybrid_context(vis["placements"], {}, self.units)["reserved_windows"]
        self.assertEqual([w["label"] for w in windows], ["Subscribe page"])
        self.assertLessEqual(windows[0]["start_sec"], 18.8 - 4)
        self.assertGreaterEqual(windows[0]["end_sec"], 20.8 + 2.5)

    def check(self, clips, runs, fps, a, b):
        spot = sub.plan(clips, runs, fps, a, b)
        self.assertNotIn("error", spot)
        self.assertEqual(sum(n for _, n in spot["spans"]), spot["count"])
        i = 0
        for sec, n in spot["spans"]:
            for k in range(n):
                t = spot["start"] + int(i * fps / 30 + 1e-6)
                under = next(x + t - off for x, y, off in clips if off <= t < off + y - x) / fps
                self.assertLess(abs(sec + k / 30 - under), 1.01 / fps, f"picture {i}")
                i += 1
        self.assertLessEqual(spot["start"] + spot["frames"], runs[-1][1])
        return spot

    def test_the_small_video_follows_every_cut(self):
        for fps in (30.0, 60.0, 60000 / 1001, 24.0):
            f = lambda s: round(s * fps)  # noqa: E731, B023
            clips, off = [], 0
            for a, b in ((10, 15.03), (15.9, 17.21), (17.6, 21.37), (21.9, 40)):
                clips.append((f(a), f(b), off))
                off += f(b) - f(a)
            spot = self.check(clips, [(0, off)], fps, 18.8, 20.8)
            self.assertAlmostEqual(spot["sub_at"], sub.LEAD + 0.05, delta=0.05)
            self.assertAlmostEqual(spot["bell_at"] - spot["sub_at"], 2.0, delta=0.05)
            self.assertGreater(len(spot["spans"]), 2)

    def test_right_after_a_pause_the_click_waits_for_the_zoom(self):
        spot = self.check([(540, 1200, 100)], [(100, 760)], 30.0, 18.8, 20.8)
        self.assertEqual((spot["start"], spot["sub_at"]), (100, sub.MIN_LEAD))

    def test_no_room_or_no_line_says_so(self):
        self.assertIn("error", sub.plan([(300, 600, 0)], [(0, 300)], 30.0, 18.8, 20.8))
        self.assertIn("error", sub.plan([(540, 640, 0)], [(0, 100)], 30.0, 18.8, 20.8), "a pause before it and one right after")
        self.assertIn("error", sub.plan([(300, 500, 0)], [(0, 200)], 30.0, 18.8, 20.8))

    def test_a_retake_right_after_the_line_makes_it_shorter_and_never_drops_it(self):
        for fps in (30.0, 60.0, 60000 / 1001, 24.0):
            for sec in (1.3, 1.6, 2.0, 2.3, 2.8, 3.3, 3.8):  # from "subscribe" to the gap
                f = lambda s: round(s * fps)  # noqa: E731, B023
                spot = self.check([(f(10), f(18.8 + sec), 0)], [(0, f(18.8 + sec) - f(10))], fps, 18.8, 20.0)
                self.assertEqual(spot["like_at"] == sub.NEVER, sec < 3.4, sec)
                self.assertGreaterEqual(spot["sub_at"], sub.LEAD - sub.EARLY)
                self.assertGreaterEqual(spot["bell_at"] - spot["sub_at"], 0.699)
                self.assertLessEqual(spot["bell_at"] + sub.CLOSE, spot["length"] + 0.01)

    def test_other_graphics_end_before_it_or_wait(self):
        item = lambda a, d: {"tl_pos": a, "dur_f": d}  # noqa: E731
        before, during, short, after = item(0, 200), item(250, 280), item(270, 40), item(900, 90)
        items = [before, during, after]
        self.assertEqual(sub.make_room(items, 150, 400, 30.0, [(0, 1200)]), [])
        self.assertEqual((before["dur_f"], during["tl_pos"], during["dur_f"]), (148, 401, 129))
        self.assertTrue(during["waits"])
        self.assertEqual(after, item(900, 90))
        tight = [short, item(420, 200)]
        self.assertEqual(sub.make_room(tight, 150, 400, 30.0, [(0, 1200)]), [short])
        self.assertEqual(len(tight), 1)


if __name__ == "__main__":
    unittest.main()
