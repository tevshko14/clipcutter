"""Regression tests for the December 2026 audit: real FFmpeg renders of Shorts."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cc_loudness as loudness
import cc_short_audio as short_audio
import cc_short_video as sv
import cc_shorts as sh


def _ff(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def _clip(path, color, dur=3.0, tone=300, audio=True):
    a = ["-f", "lavfi", "-i", f"sine=frequency={tone}:sample_rate=48000:duration={dur}"] if audio else []
    _ff("-f", "lavfi", "-i", f"color={color}:s=640x360:r=30:d={dur},noise=alls=25:allf=t", *a, "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if audio else []), path)
    return path


def _pixel(path, t, x, y, pix="rgb24"):
    n = {"rgb24": 3, "rgba": 4}[pix]
    out = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                                   "-vf", f"format={pix},crop=2:2:{x}:{y}", "-f", "rawvideo", "-pix_fmt", pix, "-"])
    return tuple(out[:n])


def _tone_level(path, freq, start=0.0, dur=3.0):
    err = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(start), "-t", str(dur), "-i", str(path), "-af",
                          f"bandpass=f={freq}:width_type=h:w=40,bandpass=f={freq}:width_type=h:w=40,volumedetect",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(err.split("mean_volume:")[1].split("dB")[0])


class RenderCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = _clip(self.root / "cam.mp4", "blue")

    def compose(self, name="out.mp4", src=None, **spec):
        return sv.compose_vertical_short(
            {"source_video": str(src or self.src), "segments": [{"start": 0, "end": 3}], "caption_style": "off",
             "color_look": "raw", **spec},
            self.root / name, work_dir=self.root / "work",
        )


class InsertAudio(RenderCase):
    def test_split_screen_keeps_featured_clip_audio(self):
        # Two or more slices: the joined parts are deleted, and the mix used to read them afterwards.
        ins = _clip(self.root / "ins.mp4", "red", tone=2000)
        self.compose(layout="split_media_top", custom_assets_only=True, beats=[
            {"id": "v", "kind": "video", "video_path": str(ins), "audio_mode": "featured_clip", "start": 0, "end": 1.6}])
        out = self.root / "out.mp4"
        self.assertGreater(_tone_level(out, 2000, 0.2, 1.2), _tone_level(out, 300, 0.2, 1.2) + 10)
        self.assertGreater(_tone_level(out, 300, 1.9, 0.9), _tone_level(out, 2000, 1.9, 0.9) + 10)

    def test_changing_the_insert_start_rebuilds_the_reel(self):
        two = self.root / "two.mp4"
        _ff("-i", _clip(self.root / "r.mp4", "red"), "-i", _clip(self.root / "g.mp4", "lime"),
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", two)
        beat = {"id": "v", "kind": "video", "video_path": str(two), "fit": "cover", "start": 0, "end": 3}
        self.compose("a.mp4", layout="split_media_top", beats=[beat])
        self.compose("b.mp4", layout="split_media_top", beats=[{**beat, "video_start": 3.0}])
        r, g, _ = _pixel(self.root / "a.mp4", 1, 540, 540)
        self.assertGreater(r, g)
        r, g, _ = _pixel(self.root / "b.mp4", 1, 540, 540)
        self.assertGreater(g, r)


class FloatingCard(RenderCase):
    def test_uploaded_image_shows_for_the_whole_beat(self):
        img = self.root / "chart.png"
        _ff("-f", "lavfi", "-i", "color=red:s=800x400", "-frames:v", 1, img)
        self.compose(layout="floating_card", beats=[
            {"id": "i", "kind": "image", "image_path": str(img), "start": 0.5, "end": 2.8}])
        mid_y = sv.FLOAT_CARD_Y + sv.FLOAT_CARD_BOX_H // 2
        for t in (1.0, 2.6):
            r, _, b = _pixel(self.root / "out.mp4", t, 540, mid_y)
            self.assertGreater(r, b + 80, f"card missing at {t}s")
        r, _, b = _pixel(self.root / "out.mp4", 1.0, 540, 1500)
        self.assertGreater(b, r + 80, "camera covered")

    def test_motion_card_holds_past_its_render_and_keeps_alpha(self):
        card = self.root / "m.mov"
        _ff("-f", "lavfi", "-i", "color=red:s=1080x300:r=30:d=0.5", "-vf", "format=rgba,pad=1080:1920:0:200:color=black@0",
            "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", card)
        out = sv.build_floating_card_clip({"id": "m", "kind": "motion"}, 2.0, self.root / "held.mov", {"m": str(card)})
        self.assertAlmostEqual(sv._probe_media(out)["duration"], 2.0, delta=0.1)
        self.assertGreater(_pixel(out, 1.8, 540, 350, "rgba")[3], 230)
        self.assertLess(_pixel(out, 1.8, 540, 1500, "rgba")[3], 20)


class SoundDesign(RenderCase):
    def _stems(self, *_a, **_k):
        wav = self.root / "sfx.wav"
        _ff("-f", "lavfi", "-i", "sine=frequency=5000:sample_rate=48000:duration=3", wav)
        return {"sfx_wav": str(wav), "music_wav": ""}

    def test_backup_has_voice_and_insert_audio_but_no_effects(self):
        out = self.root / "out.mp4"
        ins = _clip(self.root / "ins.mp4", "red", tone=2000)
        backup = short_audio.clean_voice_backup_path(out)
        with patch.object(short_audio, "build_audio_stems_for_short", self._stems):
            self.compose(layout="split_media_top", beats=[
                {"id": "v", "kind": "video", "video_path": str(ins), "audio_mode": "ducked", "start": 0, "end": 3}])
        self.assertGreater(_tone_level(out, 5000), -45)
        self.assertGreater(_tone_level(backup, 300), -35)
        self.assertGreater(_tone_level(backup, 2000), -50)
        self.assertLess(_tone_level(backup, 5000), -55)

    def test_a_finished_short_is_at_the_usual_level(self):
        res = self.compose(layout="full_bleed_cutaway", beats=[])
        self.assertAlmostEqual(loudness.measure(res["output_path"])["lufs"], loudness.TARGET, delta=0.7)
        voice = short_audio.clean_voice_backup_path(Path(res["output_path"]))
        self.assertLess(loudness.measure(voice)["lufs"], loudness.TARGET - 3)  # as recorded, for a later remix

    def test_failed_render_keeps_the_old_backup(self):
        out = self.root / "out.mp4"
        backup = short_audio.clean_voice_backup_path(out)
        out.write_bytes(b"old video")
        backup.write_bytes(b"old voice")
        with patch.object(sv, "_publish_short", side_effect=RuntimeError("disk full")), \
                patch.object(short_audio, "build_audio_stems_for_short", self._stems):
            with self.assertRaises(RuntimeError):
                self.compose(layout="full_bleed_cutaway", beats=[])
        self.assertEqual((out.read_bytes(), backup.read_bytes()), (b"old video", b"old voice"))

    def test_silent_source_can_still_get_sound_design(self):
        silent = _clip(self.root / "mute.mp4", "blue", audio=False)
        with patch.object(short_audio, "build_audio_stems_for_short", self._stems):
            self.compose(src=silent, layout="full_bleed_cutaway", beats=[])
        self.assertGreater(_tone_level(self.root / "out.mp4", 5000), -45)


class StitchCache(RenderCase):
    def test_interrupted_stitch_leaves_no_reusable_file(self):
        work = self.root / "w"
        real = subprocess.run

        def killed(cmd, *a, **k):
            res = real(cmd, *a, **k)
            if cmd[0] == "ffmpeg":
                res.returncode = 255
            return res

        with patch.object(sv.subprocess, "run", killed), self.assertRaises(RuntimeError):
            sv._extract_stitched_source(self.src, [{"start": 0, "end": 2}], work / "stitched.mp4", color_look="raw")
        self.assertEqual([p.name for p in work.glob("stitched*.mp4")], [])


class ResolveLayers(RenderCase):
    def _export(self, layout, beats):
        import cc_db
        out = self.root / "short.mp4"
        self.compose("short.mp4", layout=layout, beats=beats)
        with patch.object(cc_db, "DB_PATH", self.root / "t.db"), \
                patch.object(sh, "SHORTS_CACHE_DIR", self.root / "cache"), \
                patch.object(sh, "SHORTS_OUT_DIR", self.root / "shorts_out"):
            cc_db.init_db()
            sid = sh.create_short_job(source_kind="file", layout=layout, spec={
                "source_video": str(self.src), "segments": [{"start": 0, "end": 3}], "caption_style": "off",
                "beats": beats, "layout": layout})["id"]
            sh.update_short_job(sid, status="ready", output_mp4_path=str(out),
                                render_meta={"duration_sec": 3.0, "resolve_base": str(out)})
            res = sh.export_short_job_fcpxml(sid)
        return res

    def _beat_clips(self):
        return [p for p in self.root.rglob("01_v*") if p.suffix in (".mov", ".mp4")]

    def test_split_screen_layer_leaves_the_speaker_visible(self):
        img = self.root / "chart.png"
        _ff("-f", "lavfi", "-i", "color=red:s=800x800", "-frames:v", 1, img)
        self._export("split_media_top", [{"id": "v1", "kind": "image", "image_path": str(img), "start": 0, "end": 3}])
        clips = self._beat_clips()
        self.assertEqual(len(clips), 1, clips)
        self.assertGreater(_pixel(clips[0], 1, 540, 500, "rgba")[3], 230)
        self.assertLess(_pixel(clips[0], 1, 540, 1500, "rgba")[3], 20)

    def test_floating_card_layer_is_transparent_around_the_card(self):
        img = self.root / "chart.png"
        _ff("-f", "lavfi", "-i", "color=red:s=800x400", "-frames:v", 1, img)
        self._export("floating_card", [{"id": "v1", "kind": "image", "image_path": str(img), "start": 0, "end": 3}])
        clips = self._beat_clips()
        self.assertEqual(len(clips), 1, clips)
        self.assertLess(_pixel(clips[0], 1, 540, 1500, "rgba")[3], 20)

    def test_edited_clip_settings_mark_exported_media_stale(self):
        dst = self.root / "a.mov"
        dst.write_bytes(b"x" * 5000)
        self.assertTrue(sh._export_media_stale(dst, self.src, {"dur": 3}))
        sh._mark_export_media(dst, self.src, {"dur": 3})
        self.assertFalse(sh._export_media_stale(dst, self.src, {"dur": 3}))
        self.assertTrue(sh._export_media_stale(dst, self.src, {"dur": 4}))


if __name__ == "__main__":
    unittest.main()
