"""The film reel title: where it goes, how long the pause is, and what happens when it can't be made."""
import copy
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import cc_roughcut as rc
import cc_title_reel as tr


def seconds(v):
    n, _, d = v.rstrip("s").partition("/")
    return float(n) / float(d or 1)


class TitleReel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        reel = self.dir / "reel"
        reel.mkdir()
        for n in [n for s in tr.SIDES.values() for n in s] + ["sample"]:
            (reel / f"{n}.mp4").write_bytes(b"x")
        (reel / "face.png").write_bytes(b"x")
        for name, value in (("REEL_DIR", reel), ("SAMPLE", reel / "sample.mp4")):
            p = mock.patch.object(tr, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.own = self.dir / "own.mp4"
        self.own.write_bytes(b"x")
        self.asked = []
        self.video = self.dir / "rec.mp4"
        self.video.write_bytes(b"x")
        self.card = {
            "id": "t", "kind": "title_card", "enabled": True, "file_path": str(self.own), "filename": "own.mp4", "media_type": "video",
            "width": 1920, "height": 1080, "fps_num": 60, "fps_den": 1, "has_audio": False, "duration_sec": 3.0, "native_duration_sec": 3.0,
            "start_sec": 9.0, "split_sec": 10.0, "end_sec": 12.0, "lead_in_sec": 1.0, "gap_sec": 2.2, "note": "own",
        }

    def test_the_ten_clips_around_the_middle_are_fixed(self):
        self.assertEqual(sum(len(s) for s in tr.SIDES.values()), 10)

    def test_the_whole_title_fits_in_the_pause(self):
        p = tr.apply({"placements": [self.card]}, {})["placements"][0]
        self.assertAlmostEqual(p["lead_in_sec"] + p["gap_sec"], tr.LENGTH + tr.BEAT, places=1)
        self.assertLess(p["end_sec"], 10.2, "graphics may start right after the phrase, because the title plays in the pause")

    def test_most_of_it_plays_over_the_end_of_the_hook(self):
        p = tr.apply({"placements": [self.card]}, {})["placements"][0]
        self.assertEqual((p["lead_in_sec"], p["start_sec"]), (5.92, 4.08))
        units = [{"start": 2.0, "end": 6.0, "keep": True}, {"start": 6.0, "end": 8.0, "keep": False}, {"start": 8.0, "end": 10.0, "keep": True}]
        for _ in range(2):  # a stretch that was cut out doesn't count
            p = tr.apply({"placements": [p]}, {}, units)["placements"][0]
            self.assertAlmostEqual(p["start_sec"], 2.08, places=3)

    def test_a_title_saved_by_an_older_version_goes_back_right(self):
        p = tr.apply({"placements": [self.card]}, {})["placements"][0]
        p["start_sec"] = 9.0
        del p["plain"]["start_sec"]
        self.assertEqual(tr.apply({"placements": [copy.deepcopy(p)]}, {})["placements"][0]["start_sec"], 4.08)
        self.assertEqual(tr.apply(tr.apply({"placements": [copy.deepcopy(p)]}, {}), {"title_style": "file"})["placements"][0]["start_sec"], 9.0)
        self.assertEqual(tr.apply({"placements": [p]}, {"title_style": "file"})["placements"][0]["start_sec"], 9.0)

    def test_switching_back_restores_his_own_title_exactly(self):
        before = copy.deepcopy(self.card)
        vis = {"placements": [self.card]}
        tr.apply(vis, {})
        tr.apply(vis, {})
        tr.apply(vis, {"title_style": "file"})
        self.assertEqual(vis["placements"][0], before)

    def test_a_title_he_swapped_himself_is_left_alone(self):
        self.card["own_title"] = True
        before = copy.deepcopy(self.card)
        self.assertEqual(tr.apply({"placements": [self.card]}, {})["placements"][0], before)

    def test_without_its_clips_his_own_title_is_used(self):
        (tr.REEL_DIR / "left3.mp4").unlink()
        before = copy.deepcopy(self.card)
        self.assertEqual(tr.apply({"placements": [self.card]}, {})["placements"][0], before)

    def test_with_no_other_title_the_phrase_is_still_found(self):
        self.assertEqual(tr.card_cfg({})["path"], str(tr.SAMPLE))
        self.assertEqual(tr.card_cfg({"title_style": "file"})["path"], "")
        self.card["file_path"] = str(tr.SAMPLE)
        vis = {"placements": [self.card]}
        tr.apply(vis, {})
        self.assertFalse(tr.apply(vis, {"title_style": "file"})["placements"][0]["enabled"])
        self.assertTrue(tr.apply(vis, {})["placements"][0]["enabled"])

    def export(self, make, cuts=((0, 900),), graphics=(), **more):
        vis = tr.apply({"placements": [self.card]}, {})
        vis["placements"] += [{"id": f"g{i}", "kind": "slide", "enabled": True, "file_path": str(self.own), "filename": f"g{i}", "media_type": "video", "width": 1920,
                               "height": 1080, "duration_sec": b - a, "start_sec": a, "end_sec": b} for i, (a, b) in enumerate(graphics)]
        out, total = self.dir / "o.fcpxml", sum(b - a for a, b in cuts)
        clips = [{"index": i, "start_frame": a, "end_frame": b, "duration_frames": b - a} for i, (a, b) in enumerate(cuts)]
        rc.export_fcpxml(
            str(self.video), {"duration": 30.0, "fps_num": 30, "fps_den": 1, "width": 1920, "height": 1080, "has_audio": True},
            {"clips": clips, "total_frames": total, "fps_num": 30, "fps_den": 1, "raw_duration": 30.0, "kept_duration": total / 30}, str(out),
            mode="prevet_multitrack", visuals=vis["placements"], make_title=make, **{"units": [], **more},
        )
        return ET.parse(out).getroot()

    def made(self, shown):
        self.asked.append(shown)
        (self.dir / "made.mp4").write_bytes(b"x")
        return str(self.dir / "made.mp4")

    def placed(self, root, name):
        """Where a file plays in the timeline: (start, length) in seconds."""
        ref = next(a.get("id") for a in root.iter("asset") if a.get("name") == name)
        return [(seconds(c.get("offset")) - seconds(host.get("start")) + seconds(host.get("offset")), seconds(c.get("duration")))
                for host in root.find(".//spine") for c in host if c.get("ref") == ref]

    def test_the_export_makes_it_for_the_frames_it_covers(self):
        root = self.export(self.made)
        self.assertEqual(len(self.asked), 1)
        (at, pictures), = self.asked[0]
        self.assertAlmostEqual(at, 4.0667, places=3)  # 178 frames before the last word at 10.0
        self.assertEqual(pictures, 222)
        src = [m.get("src") for m in root.iter("media-rep")]
        self.assertTrue(any(s.endswith("/made.mp4") for s in src))
        self.assertFalse(any("sample.mp4" in s for s in src), "the stand-in must never reach Resolve")
        (start, length), = self.placed(root, "made.mp4")
        gap = next(g for g in root.iter("gap") if "Title Card" in g.get("name"))
        self.assertAlmostEqual(start, at, places=3)
        self.assertAlmostEqual(length, tr.LENGTH, places=2)
        self.assertAlmostEqual(seconds(gap.get("offset")), 10.0, places=2)
        self.assertAlmostEqual((10.0 - start) / length, 0.8, places=2)
        self.assertAlmostEqual(seconds(gap.get("offset")) + seconds(gap.get("duration")), start + length + tr.BEAT, places=2)
        self.assertAlmostEqual(seconds(root.find(".//sequence").get("duration")), 30 + seconds(gap.get("duration")), places=2)

    def test_its_picture_follows_the_cuts_under_it(self):
        root = self.export(self.made, cuts=((0, 150), (210, 300), (330, 900)))
        self.assertAlmostEqual(self.placed(root, "made.mp4")[0][0], (240 - 178) / 30, places=3)
        first, second = self.asked[0]
        self.assertAlmostEqual(first[0], 62 / 30, places=3)
        self.assertEqual(first[1], 88)  # up to the cut at frame 150
        self.assertAlmostEqual(second[0], 7.0, places=3)
        self.assertEqual(second[1], 134)

    def test_a_short_hook_gets_a_longer_pause(self):
        root = self.export(self.made, cuts=((240, 300), (330, 900)))
        gap = next(g for g in root.iter("gap") if "Title Card" in g.get("name"))
        self.assertEqual(self.placed(root, "made.mp4"), [(0.0, 7.4)])
        self.assertAlmostEqual(seconds(gap.get("duration")), 7.4 - 2 + tr.BEAT, places=2)

    def test_it_never_reaches_across_a_spare_clip(self):
        cut = {"uid": 1, "start": 5.2, "end": 6.8, "keep": False, "cut_category": "repeat", "text": "again"}
        root = self.export(self.made, cuts=((0, 150), (210, 300), (330, 900)), units=[cut], prevet_data={"take_clusters": []})
        self.assertAlmostEqual(self.asked[0][0][0], 7.0, places=3)

    def test_graphics_keep_out_of_its_way(self):
        left = []
        root = self.export(self.made, graphics=((1.0, 6.0), (7.0, 9.5), (12.0, 15.0)), under_title=left)
        self.assertEqual([v["filename"] for v in left], ["g1"])
        a, b = sorted(self.placed(root, "own.mp4"))
        self.assertAlmostEqual(a[0], 1.0, places=2)
        self.assertAlmostEqual(a[0] + a[1], 4.0, places=2)
        self.assertGreater(b[0], 10.0 + 1.5)

    def test_two_exports_at_once_never_share_a_file(self):
        busy, most, lock = [0], [0], threading.Lock()

        def slow(*_a):
            with lock:
                busy[0] += 1
                most[0] = max(most[0], busy[0])
            time.sleep(0.03)
            with lock:
                busy[0] -= 1
            return "x.mp4"

        with mock.patch.object(tr, "_render", slow):
            jobs = [threading.Thread(target=tr.render, args=("A", "a", "s", (), 1.0, self.dir, None)) for _ in range(4)]
            [t.start() for t in jobs]
            [t.join() for t in jobs]
        self.assertEqual(most[0], 1)

    def test_a_second_click_on_export_follows_the_first(self):
        import clipcutter as cc
        go, ran = threading.Event(), []

        def core(job_id, data, task_id=None):
            ran.append(job_id)
            go.wait(5)
            return {"ok": True}, 200

        with mock.patch.object(cc, "_run_roughcut_export_core", core), cc.app.test_request_context():
            def click(job, look):
                with cc.app.test_request_context(json={"async": True, "color_look": look}):
                    return cc.api_roughcut_export(job).get_json()["task_id"]
            try:
                first = click("twice", "look2")
                self.assertEqual(click("twice", "look2"), first)
                self.assertNotEqual(click("twice", "look1"), first)
                self.assertNotEqual(click("other", "look2"), first)
            finally:
                go.set()
        self.assertEqual(sorted(ran), ["other", "twice", "twice"])

    def test_a_failure_reaches_the_export_so_it_can_use_the_other_title(self):
        def fail(_shown):
            raise tr.TitleFailed("no")
        with self.assertRaises(tr.TitleFailed):
            self.export(fail)


if __name__ == "__main__":
    unittest.main()
