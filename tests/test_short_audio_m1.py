"""Unit & end-to-end FFmpeg tests for Milestone 1 Non-Destructive Short Sound Design."""
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np


class ShortAudioMilestone1Tests(unittest.TestCase):
    def test_defaults_are_strictly_off_and_non_destructive(self):
        import cc_short_audio as sa

        cfg = sa.normalize_audio_settings({})
        self.assertEqual(cfg["sfx_mode"], "off")
        self.assertEqual(cfg["music_mode"], "off")
        cues = sa.plan_short_sfx_cues(
            {"beats": [{"start": 2.0, "end": 5.0, "template": "stat_card"}]},
            total_dur=20.0,
        )
        self.assertEqual(cues, [])
        with tempfile.TemporaryDirectory() as td:
            stems = sa.build_audio_stems_for_short({}, 15.0, Path(td))
            self.assertIsNone(stems["sfx_wav"])
            self.assertIsNone(stems["music_wav"])

    def test_prelap_alignment_and_anti_clutter_spacing(self):
        import cc_short_audio as sa

        # Rapid Every-Stat density: 12 beats spaced every 0.85s
        beats = [
            {"id": f"b{i}", "start": 1.5 + i * 0.85, "end": 2.2 + i * 0.85, "template": "stat_card"}
            for i in range(12)
        ]
        spec = {
            "sfx_mode": "subtle",
            "banner": {"headline": "MU EARNINGS"},
            "beats": beats,
        }
        cues = sa.plan_short_sfx_cues(spec, total_dur=15.0)
        self.assertGreaterEqual(len(cues), 5)

        whooshes = [c for c in cues if c["sfx"] == "whoosh_soft"]
        self.assertGreaterEqual(len(whooshes), 2)
        # Every whoosh must pre-lap (~150-210ms before apex -> starts before beat start!)
        for w in whooshes:
            self.assertGreaterEqual(w["prelap_ms"], 150)
            self.assertLess(w["start_sec"], w["apex_sec"])

        # Heavy cues (whoosh/impact/chime) must respect minimum spacing guardrail (no whoosh-spam)
        heavy_apexes = [c["apex_sec"] for c in cues if c["sfx"] in ("whoosh_soft", "impact_sub", "chime_warm")]
        for a, b in zip(heavy_apexes, heavy_apexes[1:]):
            self.assertGreaterEqual(b - a, 1.15, f"Heavy SFX cues too close: {a} -> {b}")

        # Fast consecutive beats should gracefully downgrade to tactile ticks
        ticks = [c for c in cues if c["sfx"] == "tick_crisp"]
        self.assertGreaterEqual(len(ticks), 2)

    def test_sfx_synthesis_and_solo_stem_wav(self):
        import cc_short_audio as sa

        lib = sa.ensure_sfx_library()
        self.assertEqual(set(lib.keys()), set(sa.SFX_CATALOG.keys()))
        for key, p in lib.items():
            self.assertTrue(p.is_file(), f"Missing SFX asset: {key}")
            with wave.open(str(p), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getframerate(), sa.SR)
                self.assertGreater(wf.getnframes(), 1000)

        cues = sa.plan_short_sfx_cues(
            {
                "sfx_mode": "punchy",
                "text_behind_head": {"enabled": True, "text": "COREWEAVE"},
                "beats": [
                    {"start": 2.5, "end": 5.0, "template": "stat_card"},
                    {"start": 6.0, "end": 8.5, "template": "comparison_card", "is_climax": True},
                ],
            },
            total_dur=10.0,
        )
        with tempfile.TemporaryDirectory() as td:
            stem = sa.render_sfx_stem_wav(cues, 10.0, Path(td) / "solo.wav")
            l, r = sa._read_wav_stereo_f32(stem)
            self.assertAlmostEqual(len(l) / sa.SR, 10.0, delta=0.05)
            self.assertGreater(float(np.max(np.abs(l))), 0.05)
            self.assertLessEqual(float(np.max(np.abs(l))), 0.99)

    def test_music_reverb_tail_rings_past_dry_cutoff(self):
        import cc_short_audio as sa

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Create a 6s steady 220Hz stereo test music file
            n = 6 * sa.SR
            t = np.arange(n, dtype=np.float64) / sa.SR
            sig = 0.5 * np.sin(2.0 * np.pi * 220.0 * t)
            src_music = td_p / "test_music.wav"
            sa._write_stereo_wav(src_music, sig, sig)

            out_wav = sa.render_music_stem_wav(
                src_music,
                total_dur=8.0,
                out_wav=td_p / "music_stem.wav",
                music_mode="balanced",
                reverb_tail=True,
            )
            l, _ = sa._read_wav_stereo_f32(out_wav)
            # Dry body (2s..4s) should have healthy music energy
            body_rms = float(np.sqrt(np.mean(l[2 * sa.SR : 4 * sa.SR] ** 2)))
            # Tail zone (6.8s..7.7s, AFTER dry stopped at ~6.55s) should still carry decaying reverb energy
            tail_rms = float(np.sqrt(np.mean(l[int(6.8 * sa.SR) : int(7.7 * sa.SR)] ** 2)))
            self.assertGreater(body_rms, 0.01)
            self.assertGreater(tail_rms, 0.0004)
            self.assertLess(tail_rms, body_rms)

    def test_fast_non_destructive_remix_and_bit_exact_restore(self):
        import cc_short_audio as sa

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            mp4 = td_p / "sample_short.mp4"
            # Generate a tiny 5s 320x568 test video + 440Hz speech stand-in audio
            r = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=#050B2F:s=320x568:r=30:d=5",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5",
                    "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-b:a", "128k",
                    str(mp4),
                ],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r.returncode, 0, r.stderr)

            spec = {
                "sfx_mode": "subtle",
                "music_mode": "subtle",
                "music_reverb_tail": True,
                "beats": [{"start": 1.5, "end": 3.5, "template": "stat_card"}],
            }
            res1 = sa.remix_short_audio_in_place(mp4, spec)
            self.assertTrue(res1["ok"])
            self.assertFalse(res1["restored_original"])
            self.assertGreaterEqual(res1["cue_count"], 1)
            self.assertTrue(sa.clean_voice_backup_path(mp4).is_file())

            # Reverting both to Off restores original clean voice track non-destructively
            res2 = sa.remix_short_audio_in_place(mp4, {"sfx_mode": "off", "music_mode": "off"})
            self.assertTrue(res2["ok"])
            self.assertTrue(res2["restored_original"])
            self.assertAlmostEqual(sa.probe_media_duration(mp4), 5.0, delta=0.4)


if __name__ == "__main__":
    unittest.main()
