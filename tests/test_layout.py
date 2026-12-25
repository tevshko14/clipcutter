"""The look over every finished graphic: what it catches, what it leaves alone, and that it only ever leaves a note."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

import cc_layout as lay
import cc_motion as mot

NAVY = (5, 11, 47)


def text(words, left, top, right, bottom, shown=1.0, size=40, cut=0):
    return [words, left, top, right, bottom, shown, size, cut]


def film(*texts, start=0.0, seconds=3.0):
    return [{"s": start + i / 2, "t": [list(t) for t in texts]} for i in range(int(seconds * 2) + 1)]


def notes(samples, picture=None, **cue):
    return [(n["kind"], n["text"]) for n in lay.look_over({"template": "metric_compare", "look": "clean", "props": {}, **cue}, samples, lambda s: picture)]


class WhatItCatches(unittest.TestCase):
    A, B = text("FY27 Guide", 1500, 950, 1700, 980), text("FY28 Consensus", 1460, 952, 1740, 982)

    def test_two_texts_on_top_of_each_other(self):
        self.assertEqual(notes(film(self.A, self.B)), [("overlap", "“FY27 Guide” and “FY28 Consensus” are on top of each other")])

    def test_one_sliding_past_the_other_is_fine(self):
        self.assertEqual(notes(film(self.A, self.B, seconds=0.5) + film(self.A, start=1.0)), [])

    def test_short_moments_far_apart_do_not_add_up(self):
        self.assertEqual(notes([s for at in (0, 3, 6) for s in film(self.A, self.B, start=at, seconds=0.5)]), [])

    def test_a_faded_text_or_its_own_shadow_is_fine(self):
        self.assertEqual(notes(film(self.A, self.B[:5] + [0.4, 40, 0])), [])
        self.assertEqual(notes(film(self.A, text("FY27 Guide", 1502, 952, 1702, 982))), [])

    def test_neighbours_and_lines_right_below_are_fine(self):
        self.assertEqual(notes(film(self.A, text("Next", 1704, 950, 1800, 980), text("Below", 1500, 984, 1700, 1014))), [])

    def test_off_the_edge_cut_off_and_too_small(self):
        self.assertEqual(notes(film(text("Runs out", 1800, 100, 1990, 140))), [("edge", "“Runs out” runs off the edge")])
        self.assertEqual(notes(film(text("Too long", 100, 100, 300, 140, cut=1))), [("cut", "“Too long” is cut off")])
        self.assertEqual(notes(film(text("Tiny words", 100, 100, 160, 110, size=11))), [("tiny", "“Tiny words” is too small to read")])
        self.assertEqual(notes(film(text("Tiny words", 100, 100, 160, 110, size=11)), look=""), [], "the classic cards always had small labels")

    def test_words_that_have_slid_out_of_view_are_gone(self):
        self.assertEqual(notes(film(text("Leaving", 2000, 100, 2200, 140))), [])

    def test_words_as_dark_as_their_background(self):
        im = Image.new("RGB", (1920, 1080), NAVY)
        d = ImageDraw.Draw(im)
        for x in range(120, 700, 24):
            d.rectangle((x, 60, x + 12, 110), fill="black")
            d.rectangle((x, 260, x + 12, 310), fill="white")
        spots = film(text("Black title", 120, 60, 700, 110), text("White title", 120, 260, 700, 310))
        self.assertEqual(notes(spots, im.convert("RGBA")), [("dark", "“Black title” is hard to read against its background")])
        over_video = im.convert("RGBA")
        over_video.putalpha(120)
        self.assertEqual(notes(spots, over_video), [], "his video decides what is behind these")

    def test_a_number_shown_rounded(self):
        props = {"today": "$23.70", "cases": [{"name": "FY28", "eps": "$2.06", "multiple": "11.5x", "price": "$23.69"}]}
        said = lambda *w: [k for k in notes(film(*(text(x, 100 + 300 * i, 100, 300 + 300 * i, 140) for i, x in enumerate(w))), template="price_math", props=props) if k[0] == "rounded"]
        self.assertEqual(said("$2.06", "12×", "$23.70", "$23.69"), [("rounded", "11.5x is shown as 12x")])
        self.assertEqual(said("$2.06", "11.5×", "$23.70", "$23.69"), [])
        self.assertEqual(said("$2.06"), [], "a number that isn't drawn is not a rounded one")


class ItNeverGetsInTheWay(unittest.TestCase):
    def test_a_broken_check_leaves_no_note_and_no_error(self):
        self.assertEqual(lay.look_over({"template": "x"}, [{"s": 0, "t": [["bad"]]}], lambda s: None), [])
        self.assertEqual(lay.look_over({"template": "x"}, [], lambda s: None), [])
        self.assertIsNone(lay.frame_of("/nowhere.mp4")(1.0))

    def test_the_note_follows_the_render_into_the_plan(self):
        cur = {"id": "a", "template": "metric_compare", "props": {}, "duration_sec": 5}
        h = mot._cue_hash(cur)
        done = {**cur, "status": "rendered", "render_hash": h, "rendered_path": "/x.mp4", "layout": {"for": h, "notes": [{"kind": "cut", "text": "t", "at": 1}]}}
        self.assertEqual(mot.merge_render_results_into_motion({"cues": [cur]}, [done])["cues"][0]["layout"], done["layout"])
        self.assertEqual(mot._cue_hash({**cur, "layout": done["layout"], "layout_ok": ["t"]}), h, "a note must not make him render again")

    def test_its_fine_is_remembered(self):
        import clipcutter as cc

        jid, cue = "rc_layout_test", {"id": "a", "enabled": True, "template": "lower_third_stat", "start_sec": 1, "end_sec": 5, "duration_sec": 4, "props": {"headline": "Up"},
                                      "status": "planned", "layout": {"for": "h", "notes": [{"kind": "cut", "text": "“Up” is cut off", "at": 1}]}}
        with cc.with_db() as conn:
            conn.execute("INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, motion_json) VALUES (?, 'ready', '/tmp/x.mp4', '{}', ?)", (jid, json.dumps({"cues": [cue]})))
            conn.commit()
        self.addCleanup(self.drop, cc, jid)
        with mock.patch.dict(cc.app.config, TESTING=True):
            res = cc.app.test_client().put(f"/api/roughcut/jobs/{jid}/motion", json={"cue_id": "a", "layout_ok": True})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["motion"]["cues"][0]["layout_ok"], ["“Up” is cut off"])

    @staticmethod
    def drop(cc, jid):
        with cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
            conn.commit()


@unittest.skipUnless(mot.find_motion_engine_dir(), "graphics engine not installed")
class DrawnForReal(unittest.TestCase):
    def test_a_good_card_and_an_overfull_one(self):
        long = "A name that goes on and on and on and on and on and will never fit in here, whatever anybody does about it"
        card = lambda i, name: {"id": i, "enabled": True, "template": "pip_stat_frame", "transparent": True, "look": "clean", "start_sec": 0, "end_sec": 3, "duration_sec": 3.0, "status": "planned",
                                "label": i, "props": {"title": name, "heroValue": "$2.55B", "heroLabel": "Revenue", "metrics": [{"label": "Revenue", "value": "$2.55B"}, {"label": name, "value": "$612M"}]}}
        with tempfile.TemporaryDirectory() as d:
            for on in (True, False):
                with mock.patch.object(mot, "load_config", return_value={"check_graphics": on}):
                    out = {c["id"]: c for c in mot.render_motion_cues_batch([card("good", "Guide"), card("full", long)], Path(d) / str(on))}
                self.assertEqual({c["status"] for c in out.values()}, {"rendered"})
                self.assertEqual(out["good"]["layout"]["notes"], [])
                self.assertEqual({n["kind"] for n in out["full"]["layout"]["notes"]}, {"cut"} if on else set())


if __name__ == "__main__":
    unittest.main()
