"""Finding what Tevis is reading on an exhibit: right when it's clear, silent when it isn't."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import cc_exhibit_focus as ef


def line(text, y, x=0.1, step=0.01):
    words, at = [], x
    for w in text.split():
        words.append({"t": w, "b": [round(at, 4), y, round(len(w) * step, 4), 0.03]})
        at += (len(w) + 1) * step
    return {"t": text, "b": [x, y, round(at - x, 4), 0.03], "words": words}


def said(text, start=0.0):
    return [{"word": " " + w, "start": start + i * 0.4, "end": start + i * 0.4 + 0.3} for i, w in enumerate(text.split())]


class Words(unittest.TestCase):
    PAGE = [line("As discussed in prior quarters, we have extended vendor", 0.3), line("financing to two customers in the form of residual value guarantees.", 0.4),
            line("Broadcom is neither a lender nor a borrower in these transactions.", 0.5)]

    def test_finds_the_sentence_he_reads_across_two_lines(self):
        got = ef.find_focus(self.PAGE, said("Broadcom has extended financing support to two customers through a combination of residual value guarantees", 10), 10)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["kind"], len(got[0]["boxes"]), got[0]["at"]), ("text", 2, 0.8))
        self.assertTrue(got[0]["text"].startswith("extended vendor") and got[0]["text"].endswith("guarantees."))

    def test_talking_about_something_else_moves_nothing(self):
        self.assertEqual(ef.find_focus(self.PAGE, said("So what does this mean for the stock over the next year")), [])
        self.assertEqual(ef.find_focus([], said("residual value guarantees for two customers")), [])

    def test_three_words_alone_are_not_enough(self):
        self.assertEqual(ef.find_focus([line("Free cash flow (Quarterly) (Millions)", 0.8), line("Free cash flow (Annual) (Millions) total", 0.9)], said("almost as much free cash flow this year")), [])


class Numbers(unittest.TestCase):
    def page(self, *labels):
        return [line("Revenue (Millions)", 0.9)] + [line(t, 0.3, x) for t, x in labels]

    def test_matches_a_number_he_rounds_to_the_one_on_the_chart(self):
        got = ef.find_focus(self.page(("2,973", 0.2), ("7,880", 0.4), ("11,050", 0.6)), said("increased to about 11 billion this quarter"))
        self.assertEqual([g["text"] for g in got], ["11,050"])

    def test_two_possible_bars_means_no_move(self):
        self.assertEqual(ef.find_focus(self.page(("10,950", 0.2), ("11,050", 0.6)), said("about 11 billion this quarter")), [])

    def test_the_exact_number_wins_over_a_near_one(self):
        got = ef.find_focus(self.page(("157.1", 0.2), ("157", 0.6)), said("it generated $157 million in net income"))
        self.assertEqual([(g["text"], g["boxes"][0][0]) for g in got], [("157", 0.6)])

    def test_the_scale_beside_a_chart_is_not_a_result(self):
        axis = [line(t, y, 0.9) for t, y in (("200", 0.2), ("150", 0.3), ("100", 0.4), ("50", 0.5))]
        self.assertEqual(ef.find_focus(self.page(("148", 0.2)) + axis, said("roughly 150 million")), [])

    def test_a_percent_is_not_an_amount(self):
        self.assertEqual(ef.find_focus(self.page(("76", 0.2)), said("roughly 76% of revenue")), [])

    def test_split_speech_numbers_are_joined(self):
        words = [{"word": " $1", "start": 1.0}, {"word": ".5", "start": 1.2}, {"word": " billion", "start": 1.4}]
        self.assertEqual([(n["v"], n["scale"]) for n in ef._spoken_numbers(words)], [(1.5, 1e9)])

    def test_the_box_covers_the_bar_under_the_number(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGB", (1000, 600), (44, 44, 52))
            draw = ImageDraw.Draw(im)
            draw.rectangle((480, 200, 520, 500), fill=(240, 170, 60))
            im.save(Path(d) / "a.png")
            x, y, w, h = ef.with_bar(Path(d) / "a.png", [0.48, 0.29, 0.04, 0.03])
            self.assertAlmostEqual(y, 0.29, places=2)
            self.assertAlmostEqual(y + h, 501 / 600, places=2)
            self.assertAlmostEqual(w, 0.041, places=2)
            self.assertEqual(ef.with_bar(Path(d) / "a.png", [0.1, 0.29, 0.04, 0.03]), [0.1, 0.29, 0.04, 0.03])


if __name__ == "__main__":
    unittest.main()
