"""A recording whose picture starts after its sound comes out of the color step starting together."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2

import cc_color as col
import cc_title_reel as tr


def run(*cmd):
    return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, cmd)], check=True, capture_output=True, timeout=60)


def starts(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,start_time,nb_frames", "-of", "json", str(p)], capture_output=True, text=True)
    return {s["codec_type"]: (round(float(s["start_time"]), 3), int(s["nb_frames"])) for s in json.loads(out.stdout)["streams"]}


class PictureStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        # Every picture has its own brightness: 40 + 2 x its number
        run("-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=3,format=gray,geq=lum='40+2*N',format=yuv420p", "-c:v", "libx264", "-bf", "0", "-qp", "4", self.dir / "v.mp4")
        run("-f", "lavfi", "-i", "sine=d=3", "-c:a", "aac", self.dir / "a.m4a")

    def recording(self, late):
        out = self.dir / f"rec{late}.mp4"
        run("-itsoffset", f"{late / 30:.6f}", "-i", self.dir / "v.mp4", "-i", self.dir / "a.m4a", "-map", "0:v", "-map", "1:a", "-c", "copy", out)
        return out

    def test_a_late_picture_is_filled_in_and_the_title_matches_it(self):
        src = self.recording(1)
        self.assertEqual(starts(src)["video"], (0.033, 90))
        with mock.patch.object(col, "ffmpeg_color_filter", return_value="null"):
            out = Path(col.render_graded_video_if_needed(src, "look1", out_dir=self.dir / "o"))
        self.assertEqual(starts(out)["video"], (0.0, 91))
        self.assertEqual(starts(out)["audio"][0], starts(src)["audio"][0])
        cap, seen = cv2.VideoCapture(str(out)), []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            seen.append(float(f.mean()))
        for at in (0, 7, 29, 44, 52):  # the title asks by the second, DaVinci counts pictures
            tr.pictures(out, self.dir / "p", at / 30, 320, 20)
            for i in range(20):
                got = float(cv2.imread(str(self.dir / "p" / f"{i + 1}.jpg")).mean())
                nearest = min(range(len(seen)), key=lambda k: abs(seen[k] - got))
                self.assertIn(nearest, (0, 1) if at + i < 2 else (at + i,), (at, i))  # 0 and 1 are the same picture

    def test_a_late_recording_without_a_color_step_matches_too(self):
        src = self.recording(1)
        for at in (3, 29, 44):
            ((sec, n),) = tr.on_picture(str(src), [(at / 30, 10)])
            tr.pictures(src, self.dir / "p", sec, 320, n)
            for i in range(10):  # picture number k is 40 + 2 x k bright, and DaVinci counts from the first one
                self.assertAlmostEqual(self.number(cv2.imread(str(self.dir / "p" / f"{i + 1}.jpg"))), self.nth(src, at + i), delta=0.6, msg=(at, i))

    @staticmethod
    def number(img):
        return float(img.mean())

    def nth(self, src, k):
        cap = cv2.VideoCapture(str(src))
        for _ in range(k + 1):
            ok, f = cap.read()
        self.assertTrue(ok)
        return float(f.mean())

    def test_a_recording_that_starts_together_is_left_alone(self):
        self.assertEqual(tr.on_picture(str(self.recording(0)), [(1.0, 5)]), [(1.0, 5)])
        self.assertEqual(col._from_zero(self.recording(0)), "")
        self.assertEqual(col._from_zero(self.dir / "missing.mp4"), "")


if __name__ == "__main__":
    unittest.main()
