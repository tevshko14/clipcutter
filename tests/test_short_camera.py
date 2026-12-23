"""He stays in the picture through every stream layout, and captions stay off his face and off the graphics."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cc_camera as cam
import cc_live_shorts as live
import cc_short_video as sv
import cc_shorts as sh

HALF, GAP = sv.CAPTION_HALF, sv.CAPTION_GAP


class CaptionPlaces(unittest.TestCase):
    def test_a_graphic_ends_above_the_captions_wherever_he_put_them(self):
        for layout, top in (("presenter_cutout", 180), ("full_bleed_cutaway", 290)):
            for y in (700, 960, 1075, 1120, 1300, 1500):
                got = sv.caption_places(layout, y, None, None, 844)
                self.assertLess(got["floor"], got["graphic"] - HALF)
                self.assertGreaterEqual(got["floor"] - top, sv.CARD_ROOM)

    def test_his_usual_height_is_kept(self):
        got = sv.caption_places("presenter_cutout", 1075, None, None, 844)
        self.assertEqual(got["floor"], 961, "the graphic keeps its room")
        self.assertEqual(got["graphic"] - sv.CAPTION_HALF - sv.CAPTION_GAP, 961, "and the captions, one line, sit right under it")
        self.assertEqual(sv.caption_places("full_bleed_cutaway", 1200, None, None, 844)["graphic"], 1200)

    def test_on_camera_they_go_under_his_chin(self):
        for chin in (0.60, 0.66, 0.70):
            got = sv.caption_places("presenter_cutout", 1075, None, (0.25, chin), 844)["camera"]
            self.assertGreaterEqual(got - HALF, chin * sv.SHORT_H)
            self.assertLessEqual(got, 1500)

    def test_above_his_hair_when_there_is_no_room_below(self):
        got = sv.caption_places("presenter_cutout", 1075, None, (0.35, 0.80), 844)["camera"]
        self.assertLessEqual(got + HALF, 0.35 * sv.SHORT_H)

    def test_the_title_ends_above_his_hair_and_the_captions(self):
        places = sv.caption_places("presenter_cutout", 1075, None, (0.30, 0.62), 844, title_on_camera=True)
        self.assertLessEqual(sv._title_floor(places, (0.30, 0.62), True, "presenter_cutout"), 0.30 * sv.SHORT_H)
        self.assertEqual(sv._title_floor(places, None, False, "presenter_cutout"), places["floor"])

    def test_the_strip_moves_only_while_he_fills_the_screen(self):
        self.assertEqual(sv.caption_top_expr({"graphic": 1075, "camera": 1380}, []), "905")
        moving = sv.caption_top_expr({"graphic": 1075, "camera": 1380}, [(0.0, 3.0)])
        self.assertTrue(moving.startswith("if(") and moving.endswith(",1210,905)"))

    def test_full_bleed_counts_every_gap_between_graphics_as_camera(self):
        beats = [{"start": 3, "end": 6}, {"start": 8, "end": 10}]
        self.assertEqual(sv.on_camera_spans(beats, 12.0, "full_bleed_cutaway"), [(0.0, 3.0), (6.0, 8.0), (10.0, 12.0)])


class ResolveCaptions(unittest.TestCase):
    def test_the_caption_track_moves_like_the_finished_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = f"{tmp}/x.mov"
            move = sv.caption_top_expr({"graphic": 1075, "camera": 1500}, [(0.5, 1.5)])
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=white:s=1080x340:r=10:d=1.5,format=yuva444p10le",
                            "-vf", sh._place_on_canvas(0, 905, move), "-c:v", "prores_ks", "-profile:v", "4444", out], check=True, timeout=60)
            for at, top in ((0.2, 905), (1.0, 1330)):
                raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(at), "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                     capture_output=True, check=True, timeout=60).stdout
                lit = np.where(np.frombuffer(raw, np.uint8).reshape(1920, 1080)[:, 540] > 128)[0]
                self.assertAlmostEqual(int(lit[0]), top, delta=2)
                self.assertAlmostEqual(int(lit[-1]), top + 339, delta=2)


class HisCamera(unittest.TestCase):
    def test_a_middle_never_leaves_its_box(self):
        for box in ((641, 0, 638, 720), (7, 363, 224, 167), (656, 192, 592, 333)):
            x, y, w, h = cam.middle(box)
            self.assertTrue(box[0] <= x and box[1] <= y and x + w <= box[0] + box[2] and y + h <= box[1] + box[3])
            self.assertAlmostEqual(w / h, 8 / 9, delta=0.03)

    def test_a_livestream_short_follows_him(self):
        with mock.patch.object(cam, "follow", return_value=Path("/x/him.mp4")) as follow:
            self.assertEqual(sv.host_camera(Path("/x/s.mp4"), Path("/x"), {"live_clips": [1], "speaker_focus": "right"}, "presenter_cutout"), (Path("/x/him.mp4"), "auto"))
            self.assertTrue(follow.call_args.kwargs["only_him"])

    def test_two_person_layouts_are_left_alone(self):
        with mock.patch.object(cam, "follow") as follow:
            for layout in ("dual_host_stack", "full_bleed_cutaway", "floating_card"):
                self.assertEqual(sv.host_camera(Path("/x/s.mp4"), Path("/x"), {}, layout)[0], Path("/x/s.mp4"))
            follow.assert_not_called()

    def test_a_failure_falls_back_to_the_whole_recording(self):
        with mock.patch.object(cam, "follow", side_effect=RuntimeError("no")):
            self.assertEqual(sv.host_camera(Path("/x/s.mp4"), Path("/x"), {"live_clips": [1], "speaker_focus": "right"}, "presenter_cutout"), (Path("/x/s.mp4"), "right"))

    def test_a_preview_that_cannot_be_reframed_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cam, "follow", side_effect=RuntimeError("no")):
            video = Path(tmp) / "p.mp4"
            video.write_bytes(b"as it was")
            live._only_him(video, "right")
            self.assertEqual((video.read_bytes(), [p.name for p in Path(tmp).iterdir()]), (b"as it was", ["p.mp4"]))


if __name__ == "__main__":
    unittest.main()
