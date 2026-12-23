"""Cuts in a livestream Short: no word stops short, a stutter is said once, and captions and graphics move along. No AI."""
import json
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import cc_cuts as cuts
import cc_short_video as sv
import cc_shorts as sh

RATE = 16000


def w(word, start, end):
    return {"word": word, "start": start, "end": end}


class Cuts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def record(self, *loud, seconds=6.0):
        """A recording that is quiet except from a to b, for every (a, b) in `loud`."""
        t = np.arange(int(seconds * RATE)) / RATE
        x = 0.0004 * np.sin(2 * np.pi * 90 * t)
        for a, b in loud:
            on = (t >= a) & (t < b)
            x[on] += 0.3 * np.sin(2 * np.pi * 220 * t[on])
        path = self.root / f"{len(list(self.root.iterdir()))}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(RATE)
            f.writeframes((x * 32000).astype("<i2").tobytes())
        return str(path)

    def finish(self, path, words, segments, heard=(), **k):
        return cuts.finish(path, words, segments, listen=lambda sound, start: list(heard), **k)

    def test_a_word_he_runs_on_from_rings_out_but_never_into_the_next_one(self):
        words = [w("to", 1.0, 1.4), w("cancel.", 1.5, 2.0), w("Like", 2.02, 2.3)]
        path = self.record((1.0, 1.42), (1.5, 2.4))
        _, (piece,), _ = self.finish(path, words, [{"start": 0.95, "end": 2.01, "role": "hook"}])
        self.assertAlmostEqual(piece["end"], 2.08, places=2)
        self.assertGreater(piece["fade"], 0.05)
        self.assertLess(piece["end"], (2.02 + 2.3) / 2)
        said = sh.remap_words_for_segments(words, [piece])
        self.assertEqual([x["word"] for x in said], ["to", "cancel."])

    def test_a_word_that_ends_in_quiet_is_left_as_it_is(self):
        path = self.record((1.0, 1.4), (2.0, 2.4))
        segment = {"start": 0.95, "end": 1.45, "role": "hook"}
        self.assertEqual(self.finish(path, [w("yes.", 1.0, 1.4), w("So", 2.0, 2.4)], [segment])[1], [segment])

    def test_to_to_to_cancel_is_said_once_even_when_only_two_were_written_down(self):
        path = self.record((1.0, 1.6), (1.65, 1.85), (2.1, 2.25), (2.4, 2.5), (2.7, 3.4))
        words = [w("threatening", 1.0, 1.6), w("to,", 1.65, 1.85), w("to", 2.1, 2.25), w("cancel.", 2.7, 3.4)]
        words, parts, count = self.finish(path, words, [{"start": 0.95, "end": 3.5, "role": "hook"}])
        self.assertEqual(count, 1)
        self.assertEqual([x["word"] for x in sh.remap_words_for_segments(words, parts)], ["threatening", "to,", "cancel."])
        gap = (parts[0]["end"], parts[1]["start"])
        self.assertTrue(1.84 < gap[0] < 2.1 and 2.5 < gap[1] <= 2.71, gap)  # the third try, never written down, is gone too

    def test_a_stutter_only_the_sound_shows(self):
        path = self.record((1.0, 1.5), (1.6, 1.7), (1.85, 1.95), (2.1, 2.6))
        words = [w("burned", 1.0, 1.5), w("or", 1.85, 1.95), w("money", 2.1, 2.6)]
        heard = [dict(w(a, b, c), sure=0.95) for a, b, c in (("burned", 1.0, 1.5), ("or", 1.6, 1.7), ("or", 1.85, 1.95), ("money", 2.1, 2.6))]
        words, parts, count = self.finish(path, words, [{"start": 0.95, "end": 2.7, "role": "hook"}], heard)
        self.assertEqual((count, [x["word"] for x in sh.remap_words_for_segments(words, parts)]), (1, ["burned", "or", "money"]))
        unsure = [{**h, "sure": 0.3} for h in heard]
        self.assertEqual(self.finish(path, words, [{"start": 0.95, "end": 2.7}], unsure)[2], 0)

    def test_repeats_he_means_stay(self):
        for said in ("very very good", "that that is", "Nebius? Nebius has", "no, no wait", "sell it, sell it now", "5 5 billion", "China. China also"):
            texts = said.split()
            self.assertEqual(cuts._repeats(texts, [cuts._plain(t) for t in texts]), [], said)
        for said, much in (("and I think I think so", (1, 2, 2)), ("of of members", (0, 1, 2)), ("we're going going to", (1, 1, 2)), ("is, is likely", (0, 1, 2))):
            texts = said.split()
            self.assertEqual(cuts._repeats(texts, [cuts._plain(t) for t in texts]), [much], said)

    def test_no_caption_is_lost_when_a_cut_is_not_worth_making(self):
        path = self.record((1.0, 1.2), (1.35, 1.5), (1.6, 3.0))
        words = [w("so,", 0.8, 0.95), w("the", 1.0, 1.2), w("the", 1.35, 1.5), w("end", 1.6, 1.75)]
        out, parts, count = self.finish(path, words, [{"start": 0.75, "end": 1.7}])
        self.assertEqual(len(out), len(words) - count)

    def spec(self, path):
        return {"source_video": path, "segments": [{"start": 0.95, "end": 3.5, "role": "hook"}, {"start": 4.0, "end": 5.5, "role": "story"}],
                "words": [w("threatening", 0.05, 0.65), w("to,", 0.7, 0.9), w("to", 1.15, 1.3), w("Anthropic.", 1.75, 2.45), w("Bye", 2.65, 3.9)],
                "beats": [{"id": "a", "start": 0, "end": 1.5}, {"id": "b", "start": 2.55, "end": 4.05}], "live_clips": ["c"]}

    def test_captions_and_graphics_move_along_and_his_spelling_stays(self):
        path = self.record((1.0, 1.6), (1.65, 1.85), (2.1, 2.25), (2.4, 2.5), (2.7, 3.4), (4.1, 5.35))
        spec = self.spec(path)
        with patch.object(cuts.cc_align, "hear", return_value=[]):
            new = cuts.finish_spec(spec)
            self.assertEqual([x["word"] for x in new["words"]], ["threatening", "to,", "Anthropic.", "Bye"])
            lost = 4.05 - new["duration_est_sec"]
            self.assertGreater(lost, 0.6)
            self.assertAlmostEqual(new["beats"][1]["start"], 2.55 - lost, delta=0.02)
            self.assertEqual(new["beats"][1]["end"], new["duration_est_sec"])
            self.assertAlmostEqual(new["words"][-1]["start"], 2.65 - lost, delta=0.02)
            self.assertEqual(cuts.finish_spec({**spec, **new}), {}, "once is enough")
            by_hand = cuts.finish_spec({**spec, "cut_by_hand": True})
            self.assertEqual(len(by_hand["words"]), 5)

    def test_only_livestream_shorts_and_a_problem_never_stops_one(self):
        job = {"source_kind": "roughcut", "spec": {"segments": [{"start": 0, "end": 3}], "words": [w("a", 0, 1)], "source_video": "/nope.mp4"}}
        self.assertIs(sh.finish_cuts(job), job)
        live = {**job, "source_kind": "live_draft", "spec": {**job["spec"], "live_clips": ["x"]}}
        with patch.object(cuts, "_load", side_effect=OSError("gone")):
            self.assertIs(sh.finish_cuts(live), live)


class Layout(unittest.TestCase):
    def test_his_head_comes_just_under_the_captions(self):
        for caption_y in (1075, 1120):
            tall = sv.bust_height({}, caption_y, (0.36, 0.7))
            places = sv.caption_places("presenter_cutout", caption_y, (0.36, 0.7), None, tall)
            hair = sv.SHORT_H - tall * (1 - 0.36)
            self.assertTrue(40 <= hair - (places["graphic"] + sv.CAPTION_HALF) <= 60, (caption_y, hair, places))
            self.assertEqual(places["floor"], caption_y - 114, "graphics keep the room they had")

    def test_his_size_has_limits_and_his_own_setting_wins(self):
        self.assertEqual(sv.bust_height({}, 1120, None), 844)
        self.assertLessEqual(sv.bust_height({}, 1075, (0.6, 0.8)), 0.66 * sv.SHORT_H)
        self.assertEqual(sv.bust_height({"presenter_scale": 0.5}, 1120, (0.4, 0.7)), 960)
        self.assertLessEqual(round(1080 * min(0.92, sv.SHORT_W / 1266)) * 1266 / 1080, sv.SHORT_W + 2)


class InSync(unittest.TestCase):
    def test_after_many_cuts_picture_and_sound_are_still_where_the_plan_says(self):
        """26 awkward pieces of a recording that beeps and flashes at the start of each. Two batches, so the join counts too."""
        import subprocess
        with TemporaryDirectory() as d:
            src, starts, length = Path(d) / "src.mp4", [round(0.5 + i * 1.1, 3) for i in range(26)], 0.411
            on = "+".join(f"between(t,{s + 0.1:.3f},{s + 0.2:.3f})" for s in starts)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=30", "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*880*t)*({on})':s=48000:d=30",
                            "-vf", f"drawbox=color=white:t=fill:enable='{on}'", "-c:v", "libx264", "-g", "15", "-c:a", "aac", str(src)], check=True)
            out, seconds, _ = sv._extract_stitched_source(src, [{"start": s, "end": s + length} for s in starts], Path(d) / "o.mp4", color_look="raw")
            self.assertAlmostEqual(seconds, 26 * length, delta=0.05)
            sound = np.abs(np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout, "<i2").astype(float))
            light = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout, np.uint8)
            for i in (0, 7, 19, 20, 25):
                due = i * length + 0.1
                a = int((due - 0.08) * RATE)
                self.assertAlmostEqual((a + int(np.argmax(sound[a:a + RATE // 3] > 4000))) / RATE, due, delta=0.04, msg=f"sound of piece {i}")
                f = int((due - 0.08) * 30)
                self.assertAlmostEqual((f + int(np.argmax(light[f:f + 10] > 128))) / 30, due, delta=0.06, msg=f"picture of piece {i}")


if __name__ == "__main__":
    unittest.main()
