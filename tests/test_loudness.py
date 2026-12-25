"""One sound level: quiet files come up, peaks stay under the line, the picture and the original are left alone."""
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import cc_color as col
import cc_loudness as loud
import cc_resolve_read as resolve
import cc_roughcut as rc
import cc_short_audio as short_audio
import cc_short_cleanup as cleanup
import cc_shorts_qa as qa


def run(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def picture(p):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"], capture_output=True, text=True).stdout


class Loudness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.config = Path(tmp.name), {}
        for p in (mock.patch.object(loud, "_LEVELS", self.dir / "levels.json"), mock.patch.object(loud, "load_config", side_effect=lambda: self.config)):
            p.start()
            self.addCleanup(p.stop)

    def video(self, name="talk.mp4", db=-9.0, spikes=False, sound=True):
        """A steady tone at a chosen level. `spikes` adds short loud peaks, like a hard consonant."""
        out = self.dir / name
        tone = f"0.15*sin(2*PI*440*t){'+1.1*lt(mod(t,1),0.004)*sin(2*PI*900*t)' if spikes else ''}"
        run("-f", "lavfi", "-i", "testsrc=s=160x90:r=30:d=6", *(["-f", "lavfi", "-i", f"aevalsrc='{tone}|{tone}':s=48000:d=6"] if sound else []),
            *(["-af", f"volume={db}dB", "-c:a", "aac", "-b:a", "192k"] if sound else []), "-c:v", "libx264", "-pix_fmt", "yuv420p", out)
        return out

    def test_a_quiet_short_comes_up_and_the_picture_is_untouched(self):
        p = self.video()
        was, before = loud.measure(p), picture(p)
        self.assertLess(was["lufs"], -20)
        self.assertTrue(loud.level_in_place(p))
        self.assertAlmostEqual(loud.measure(p)["lufs"], -14, delta=0.7)
        self.assertEqual(picture(p), before)
        self.assertFalse(loud.level_in_place(p))  # doing it again changes nothing
        self.assertEqual([f.name for f in self.dir.glob("*.mp4")], ["talk.mp4"])

    def test_peaks_are_held_down(self):
        p = self.video(db=-3, spikes=True)
        self.assertGreater(loud.measure(p)["peak"] + loud.plan(p)["gain"], 0)  # would distort without holding them down
        self.assertTrue(loud.level_in_place(p))
        self.assertLess(loud.measure(p)["peak"], -0.4)

    def test_a_loud_one_comes_down(self):
        p = self.video(db=9)
        self.assertGreater(loud.measure(p)["lufs"], -11)
        loud.level_in_place(p)
        self.assertAlmostEqual(loud.measure(p)["lufs"], -14, delta=0.7)

    def test_silence_and_no_sound_are_left_alone(self):
        for p in (self.video("quiet.mp4", db=-60), self.video("mute.mp4", sound=False)):
            was = p.read_bytes()
            self.assertFalse(loud.level_in_place(p))
            self.assertEqual(p.read_bytes(), was)
            self.assertEqual(loud.audio_args(p), ["-c:a", "copy"])
            self.assertFalse(loud.check(p).get("note"))

    def test_off_means_off(self):
        self.config = {"even_loudness": False}
        p = self.video()
        was = p.read_bytes()
        self.assertFalse(loud.level_in_place(p))
        self.assertEqual(p.read_bytes(), was)
        self.assertEqual(loud.check(p)["note"], "")

    def test_a_failure_keeps_the_short_as_it_was(self):
        p = self.video()
        was = p.read_bytes()
        loud.plan(p)
        with mock.patch.object(loud.subprocess, "run", return_value=mock.Mock(returncode=1, stderr="no")):
            self.assertFalse(loud.level_in_place(p))
        self.assertEqual(p.read_bytes(), was)

    def test_the_recording_is_never_changed_and_its_copy_is_reused(self):
        p = self.video("790 - abc.mp4")
        was = p.read_bytes()
        out = Path(loud.copy_of(p))
        self.assertNotEqual(out, p)
        self.assertEqual(p.read_bytes(), was)
        self.assertEqual(picture(out), picture(p))
        self.assertAlmostEqual(loud.measure(out)["lufs"], -14, delta=0.7)
        self.assertTrue(resolve.is_recording(out.name, "790 - abc"))  # finished edits are still recognised
        made = out.stat().st_mtime_ns
        self.assertEqual(loud.copy_of(p), str(out))
        self.assertEqual(out.stat().st_mtime_ns, made)

    def test_the_color_look_brings_the_level_with_it(self):
        p = self.video("791 - abc.mp4")
        with mock.patch.object(col, "ffmpeg_color_filter", return_value="hue=s=1"):
            new = Path(col.render_graded_video_if_needed(p, "look1"))
            self.assertAlmostEqual(loud.measure(new)["lufs"], -14, delta=0.7)
            self.config = {"even_loudness": False}
            old = Path(col.render_graded_video_if_needed(p, "look1"))
        self.assertNotEqual(new, old)  # one made before isn't taken for one at the level
        self.assertAlmostEqual(loud.measure(old)["lufs"], loud.measure(p)["lufs"], delta=0.3)

    def test_a_note_when_it_is_off(self):
        self.assertEqual(loud.check(self.video())["note"].split(" than ")[0][-7:], "quieter")

    def test_a_short_gets_the_note_in_its_check(self):
        with mock.patch.object(qa, "generate_9frame_contact_sheet", return_value={"probe": {"has_audio": True, "duration": 6}, "frame_stats": [], "timestamps": [0.5]}), \
                mock.patch.object(qa, "_audit_short_spec_deterministically", return_value=[]):
            res = qa.run_short_visual_qa(self.video(), work_dir=self.dir, use_vision=False)
        self.assertEqual([i["category"] for i in res["issues"]], ["sound"])
        self.assertIn("quieter", res["issues"][0]["description"])

    def test_a_remix_starts_from_the_voice_as_recorded_and_ends_at_the_level(self):
        p = self.video()
        was = loud.measure(p)["lufs"]
        self.assertTrue(short_audio.ensure_clean_voice_backup(p))
        loud.level_in_place(p)
        short_audio.remix_short_audio_in_place(p, {"sfx_mode": "off", "music_mode": "off"})
        self.assertAlmostEqual(loud.measure(p)["lufs"], -14, delta=0.7)
        self.assertAlmostEqual(loud.measure(short_audio.clean_voice_backup_path(p))["lufs"], was, delta=0.2)
        self.assertIn(short_audio.clean_voice_backup_path(p), cleanup.files_of({"output_mp4_path": str(p)}))

    def test_the_ad_keeps_its_balance_in_the_export(self):
        clips = [{"index": i, "start_frame": i * 90, "end_frame": i * 90 + 90, "duration_frames": 90, "start": i * 3.0, "end": i * 3.0 + 3, "uids": [i]} for i in range(3)]
        ad = {"path": str(self.dir / "ad.mp4"), "seconds": 10, "src_seconds": 0, "after_sec": 5.9}
        for db, want in ((5.1, ["5.1dB"]), (0.0, [])):
            out = self.dir / "t.fcpxml"
            rc.export_fcpxml(str(self.dir / "v.mp4"), {"width": 1920, "height": 1080, "duration": 9.0},
                             {"clips": clips, "total_frames": 270, "fps_num": 30, "fps_den": 1, "raw_duration": 9.0}, str(out), mode="rippled", units=[], ad=ad, raise_db=db)
            root = ET.parse(out).getroot()
            self.assertEqual([v.get("amount") for v in root.iter("adjust-volume")], want)
            self.assertEqual(sum(1 for c in root.iter("asset-clip") if c.get("ref") == "r_ad"), 1)


if __name__ == "__main__":
    unittest.main()
