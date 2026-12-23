"""The film reel title: where it goes, how long the pause is, and what happens when it can't be made."""
import copy
import tempfile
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
        self.assertAlmostEqual(p["lead_in_sec"] + p["gap_sec"], tr.LENGTH + tr.BEAT, places=2)
        self.assertLess(p["end_sec"], 10.2, "graphics may start right after the phrase, because the title plays in the pause")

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

    def export(self, make):
        vis = tr.apply({"placements": [self.card]}, {})
        out = self.dir / "o.fcpxml"
        clip = {"index": 0, "start_frame": 0, "end_frame": 900, "duration_frames": 900}
        rc.export_fcpxml(
            str(self.video), {"duration": 30.0, "fps_num": 30, "fps_den": 1, "width": 1920, "height": 1080, "has_audio": True},
            {"clips": [clip], "total_frames": 900, "fps_num": 30, "fps_den": 1, "raw_duration": 30.0, "kept_duration": 30.0}, str(out), mode="prevet_multitrack", units=[], visuals=vis["placements"], make_title=make,
        )
        return ET.parse(out).getroot()

    def test_the_export_makes_it_for_the_exact_frame_it_covers(self):
        asked = []

        def make(second):
            asked.append(second)
            (self.dir / "made.mp4").write_bytes(b"x")
            return str(self.dir / "made.mp4")

        root = self.export(make)
        self.assertEqual(len(asked), 1)
        self.assertAlmostEqual(asked[0], 9.0, places=2)
        src = [m.get("src") for m in root.iter("media-rep")]
        self.assertTrue(any(s.endswith("/made.mp4") for s in src))
        self.assertFalse(any("sample.mp4" in s for s in src), "the stand-in must never reach Resolve")
        gap = next(g for g in root.iter("gap") if "Title Card" in g.get("name"))
        clip = next(c for c in root.iter("asset-clip") if c.get("ref") == next(a.get("id") for a in root.iter("asset") if a.get("name") == "made.mp4"))
        self.assertAlmostEqual(seconds(clip.get("duration")), tr.LENGTH, places=2)
        self.assertGreaterEqual(seconds(gap.get("duration")) + 1.0, tr.LENGTH)
        self.assertAlmostEqual(seconds(root.find(".//sequence").get("duration")), 30 + seconds(gap.get("duration")), places=2)

    def test_a_failure_reaches_the_export_so_it_can_use_the_other_title(self):
        def fail(_second):
            raise tr.TitleFailed("no")
        with self.assertRaises(tr.TitleFailed):
            self.export(fail)


if __name__ == "__main__":
    unittest.main()
