"""Fixing one Short: caption words, what he says next, number cards with no number, and "What's wrong with it?". No AI."""
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_short_fix as fx
import cc_short_video as sv
import cc_shorts as sh
import cc_shorts_director as director
import clipcutter as cc


def said(text, start=0.0, step=0.3):
    return [{"word": w, "start": round(start + i * step, 3), "end": round(start + i * step + step - 0.02, 3)} for i, w in enumerate(text.split())]


def text(words):
    return " ".join(w["word"] for w in words)


class Captions(unittest.TestCase):
    def test_short_words_close_together_keep_their_own_text(self):
        before = [{"word": w, "start": t, "end": t + 0.05} for w, t in (("bought", 0.0), ("a", 0.50), ("few", 0.56), ("puts", 0.9))]
        fresh = [dict(w) for w in before]
        self.assertEqual(text(fx.keep_caption_edits(fresh, before)), "bought a few puts")

    def test_his_correction_moves_along_when_the_start_changes(self):
        fresh = said("the cash -cared puts")
        before = [{**w, "start": w["start"] + 2} for w in said("the cash secured puts")]
        self.assertEqual(text(fx.keep_caption_edits(fresh, before, 2.0)), "the cash secured puts")

    def test_captions_that_were_already_doubled_repair_themselves(self):
        self.assertEqual(text(fx.keep_caption_edits(said("bought a few puts"), said("bought a a puts"))), "bought a few puts")
        self.assertEqual(text(fx.undouble(said("bought a a puts"), said("bought a few puts"))), "bought a few puts")

    def test_a_word_he_really_says_twice_stays(self):
        self.assertEqual(text(fx.undouble(said("very very good"), said("very very good"))), "very very good")


class Next(unittest.TestCase):
    WORDS = said("cash secured puts.", 0) + said("For March and June.", 1.0) + said("Wrong take here.", 2.4) + said("Fully allocated to Nebius.", 9.0) + said("Bye.", 12.0)

    def setUp(self):
        self.job = {"id": "x", "source_kind": "roughcut", "source_id": "r", "spec": {"segments": [{"start": 0.0, "end": 0.9, "role": "body"}]}}
        self.enterContext(patch.object(director, "_load_source_words_and_kept_spans", return_value=(self.WORDS, [(0.0, 2.25), (8.9, 13.0)])))
        self.enterContext(patch.object(fx, "_cut_starts", return_value=[2.4, 2.7, 3.0]))

    def test_it_lists_what_he_kept_and_skips_his_cut_takes(self):
        self.assertEqual([l["text"] for l in fx.next_lines(self.job)], ["For March and June.", "Fully allocated to Nebius.", "Bye."])

    def test_a_line_right_after_makes_the_last_piece_longer_but_never_reaches_a_cut_take(self):
        (piece,) = fx.extend_through(self.job, self.job["spec"]["segments"], fx.next_lines(self.job)[0]["through"])
        self.assertEqual(piece["start"], 0.0)
        self.assertGreater(piece["end"], 2.18)
        self.assertLess(piece["end"], 2.4)

    def test_a_line_after_a_cut_becomes_its_own_piece(self):
        pieces = fx.extend_through(self.job, self.job["spec"]["segments"], fx.next_lines(self.job)[1]["through"])
        self.assertEqual(len(pieces), 2)
        self.assertGreater(pieces[1]["start"], 8.9)
        self.assertEqual(text(sh.remap_words_for_segments(self.WORDS, pieces)), "cash secured puts. For March and June. Fully allocated to Nebius.")

    def test_nothing_left_to_add(self):
        self.job["spec"]["segments"][0]["end"] = 12.5
        self.assertEqual(fx.next_lines(self.job), [])


def card(**props):
    return {"id": "b1", "kind": "motion", "template": "short_stat_punch", "start": 0.0, "end": 4.0, "props": {"ticker": "NBIS", "headline": "The Operative Word", **props}}


class NoMadeUpNumbers(unittest.TestCase):
    def drop(self, beat, words="the operative word here is if they deliver"):
        return fx.drop_fillers([beat], {"beats": [beat]}, said(words)), beat["props"]

    def test_a_zero_he_never_said_becomes_his_words(self):
        n, props = self.drop(card(statNumber=0, statUnit="If they deliver"))
        self.assertEqual(n, 1)
        self.assertEqual(props, {"ticker": "NBIS", "headline": "The Operative Word", "statement": "If they deliver"})
        self.assertFalse(sv.nothing_to_show(card(statement="If they deliver", headline="")))

    def test_a_hundred_percent_with_no_line_uses_the_headline(self):
        _, props = self.drop(card(statNumber="100", suffix="%"))
        self.assertEqual(props, {"ticker": "NBIS", "statement": "The Operative Word"})

    def test_a_number_he_clears_leaves_his_words_big(self):
        self.assertFalse(sv.nothing_to_show(card(statNumber="", statUnit="If they deliver")))
        self.assertTrue(sv.nothing_to_show(card(statNumber="", headline="Only a title")))

    def test_a_number_he_says_stays(self):
        self.assertEqual(self.drop(card(statNumber=100, suffix="%", statUnit="Sold out"), "they are 100% sold out")[0], 0)
        self.assertEqual(self.drop(card(statNumber=12, suffix="%"))[0], 0)
        self.assertEqual(self.drop(card(statNumber=0, suffix=" Hikes"))[0], 0)

    def test_a_card_he_changed_is_left_alone(self):
        self.assertEqual(self.drop({**card(statNumber=0, statUnit="If they deliver"), "user_edited": True})[0], 0)

    def test_the_planner_is_told_what_to_do_without_a_number(self):
        self.assertIn("NEVER fill in 0, 1 or 100%", director.CARD_DESIGNS)
        self.assertIn('"statement":"If They Deliver"', director.CARD_DESIGNS)


class WhatsWrong(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        self.client = cc.app.test_client()
        with cc.app.app_context():
            self.id = sh.create_short_job(title="Nebius", source_kind="roughcut", source_id="none", spec={
                "words": said("the operative word here is if they deliver"), "segments": [{"start": 0.0, "end": 3.0}], "duration_est_sec": 3.0,
                "beats": [card(statNumber=0, statUnit="If they deliver")]})["id"]
        self.addCleanup(sh.delete_short_job, self.id)

    def ask(self, answer, note="no number, just the word IF"):
        self.prompts = []
        def ai(prompt):
            self.prompts.append(prompt)
            return answer, "test"
        with patch.object(director, "_call_director_llm", side_effect=ai), patch.object(sv, "render_short_remotion_stills", return_value={}):
            r = self.client.post(f"/api/shorts/jobs/{self.id}/graphics/b1/suggest", json={"note": note})
        return r.status_code, r.get_json()

    def test_it_sends_his_note_and_saves_nothing(self):
        before = sh.get_short_job(self.id)["spec"]["beats"]
        code, r = self.ask({"beats": [{"template": "short_stat_punch", "props": {"headline": "The operative word", "statement": "IF"}}]})
        self.assertEqual((code, r["props"]["statement"], r["unsaid"]), (200, "IF", []))
        self.assertIn("no number, just the word IF", self.prompts[0])
        self.assertIn("the operative word here is if they deliver", self.prompts[0])
        self.assertEqual(sh.get_short_job(self.id)["spec"]["beats"], before)

    def test_a_number_he_types_is_his_and_one_the_ai_adds_is_pointed_out(self):
        answer = {"beats": [{"template": "short_stat_punch", "props": {"headline": "Funding", "statNumber": 24, "prefix": "$", "suffix": "B"}}]}
        self.assertEqual(self.ask(answer, "it should say $24B")[1]["unsaid"], [])
        self.assertEqual(len(self.ask(answer, "show the funding")[1]["unsaid"]), 1)

    def test_a_graphic_it_cannot_draw_or_an_empty_one_is_refused(self):
        for answer in (None, {"beats": []}, {"beats": [{"template": "made_up", "props": {}}]}, {"beats": [{"template": "short_stat_punch", "props": {}}]}):
            code, r = self.ask(answer)
            self.assertEqual(code, 502)
            self.assertTrue(r["error"])

    def test_no_note_and_a_missing_graphic(self):
        self.assertEqual(self.ask({}, " ")[0], 400)
        r = self.client.post(f"/api/shorts/jobs/{self.id}/graphics/zz/suggest", json={"note": "x"})
        self.assertEqual(r.status_code, 404)

    def test_the_render_puts_the_card_right_first(self):
        job = sh.get_short_job(self.id)
        self.assertEqual(fx.before_render(job, job["spec"])["beats"][0]["props"]["statement"], "If they deliver")


class Backdrop(unittest.TestCase):
    def test_cards_keep_their_colors_and_the_top_gets_darker(self):
        """White stays white and navy turns darker at the top, in a real ffmpeg pass."""
        with TemporaryDirectory() as d:
            out = Path(d) / "f.png"
            fc = sv._backdrop_filter([]) + "[bg]format=rgb24[o]"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x000B29:s=1080x1920:r=30:d=0.2,drawbox=x=400:y=300:w=200:h=200:color=white:t=fill,format=yuv420p",
                            "-f", "lavfi", "-i", "color=black:s=16x16:d=0.2", "-ss", "3", "-t", "0.2", "-i", str(sv.BACKDROP), "-filter_complex", fc, "-map", "[o]", "-frames:v", "1", str(out)], check=True)
            from PIL import Image
            im = Image.open(out).convert("RGB")
            self.assertGreater(min(im.getpixel((500, 400))), 225)
            self.assertLess(sum(im.getpixel((60, 20))), sum(im.getpixel((60, 1880))))

    def test_the_line_never_jumps_where_the_loop_repeats(self):
        """Starts 30 seconds in, so the 32 second loop repeats after 2. No frame may change much more than the others."""
        import numpy as np
        fc = sv._backdrop_filter([], 30) + "[bg]crop=300:420:0:1230,scale=150:210,format=gray[o]"
        raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=0x000B29:s=1080x1920:r=30:d=4,format=yuv420p", "-f", "lavfi", "-i", "color=black:s=16x16:d=1",
                              "-stream_loop", "-1", "-i", str(sv.BACKDROP), "-filter_complex", fc, "-map", "[o]", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        change = np.abs(np.diff(np.frombuffer(raw, np.uint8).reshape(-1, 210, 150).astype(float), axis=0)).mean((1, 2))
        self.assertGreater(len(change), 110)
        self.assertGreater(float(np.median(change)), 0)
        self.assertLess(change.max(), np.median(change) * 2.5)

    def test_the_subscribe_button_fits_the_frame(self):
        self.assertLessEqual(sv.BADGE_XY[0] + sv.BADGE_SIZE[0], sv.SHORT_W)
        self.assertLessEqual(sv.BADGE_XY[1] + sv.BADGE_SIZE[1], sv.SHORT_H)


if __name__ == "__main__":
    unittest.main()
