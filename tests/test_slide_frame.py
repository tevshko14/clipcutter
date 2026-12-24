"""The moving slide background and his tag: only on full-screen slides, a few tags per video, only in an empty corner, and finished slides keep their look."""
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import cc_motion as mot
import cc_slide_frame as sf

NAVY = (5, 11, 47)


def cue(template="metric_compare", **kw):
    return {"id": "a", "enabled": True, "template": template, "transparent": False, "duration_sec": 6, "props": {"title": "Costs"}, "status": "planned", **kw}


class Frame(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.face = self.dir / "face.png"
        Image.new("RGB", (356, 356), "gold").save(self.face)
        p = patch.object(sf, "FACE_FILE", self.face)
        p.start()
        self.addCleanup(p.stop)
        sf._face.cache_clear()

    def slide(self, name, *boxes):
        im = Image.new("RGB", (1920, 1080), NAVY)
        for b in boxes:
            ImageDraw.Draw(im).rectangle(b, fill="white")
        im.save(self.dir / name)
        return self.dir / name

    def corner(self, *frames, ok=True):
        """`frames` are the filled boxes on the slide at each of the three moments."""
        asked, drawn = [], iter(frames)

        def still(inputs, frame, path):
            asked.append((inputs["backdrop"], frame))
            self.slide(path.name, *next(drawn))
            return ok

        return sf.find_corner(cue(), {"durationSec": 6.0, "backdrop": {"kind": "paper"}}, still, self.dir), asked


class Corners(Frame):
    BR, TR = (1500, 950, 1600, 1000), (1500, 90, 1600, 140)

    def test_bottom_right_first_then_top_right_then_none(self):
        self.assertEqual(sf.free_corner([self.slide("a.png")]), "br")
        self.assertEqual(sf.free_corner([self.slide("a.png", self.BR)]), "tr")
        self.assertEqual(sf.free_corner([self.slide("a.png", self.BR, self.TR)]), "")
        self.assertEqual(sf.free_corner([]), "")

    def test_a_long_title_keeps_the_tag_away(self):
        self.assertEqual(sf.free_corner([self.slide("a.png", self.BR, (120, 96, 1150, 170))]), "")

    def test_a_corner_that_fills_later_is_not_free(self):
        got, asked = self.corner([], [], [self.BR])
        self.assertEqual(got, "tr")
        self.assertEqual([f for _, f in asked], [72, 125, 174])
        self.assertTrue(all(b is None for b, _ in asked), "corners are judged on the plain slide")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["face.png"], "the pictures it checked are cleaned up")

    def test_a_check_that_fails_means_no_tag(self):
        self.assertEqual(self.corner([], ok=False)[0], "")


class Dress(Frame):
    def test_only_a_picked_slide_gets_the_tag(self):
        plain = sf.dress(cue(backdrop="paper:1"), {})
        self.assertEqual(plain, {"backdrop": {"kind": "paper"}})
        tag = sf.dress(cue(backdrop="paper:1", tag="tr"), {})["backdrop"]["tag"]
        self.assertEqual((tag["at"], tag["handle"]), ("tr", "@FunOfInvesting"))
        self.assertTrue(tag["face"].startswith("data:image/png;base64,"))
        self.assertEqual(sf.dress(cue(), {}), {})
        self.face.unlink()
        self.assertEqual(sf.dress(cue(backdrop="paper:1", tag="br"), {}), {"backdrop": {"kind": "paper"}})


def at(sec, template="news_callout", **kw):
    return cue(template, id=f"{template}{sec}", start_sec=sec, end_sec=sec + 6, backdrop="paper:1", **kw)


class Pick(Frame):
    def pick(self, todo, done=(), around=((100, 107),), corner=lambda c: "br"):
        sf.pick(todo, [*done, *todo], None if around is None else list(around), corner)
        return sorted(c["start_sec"] for c in todo if c.get("tag"))

    def test_at_most_three_and_spread_out(self):
        got = self.pick([at(s) for s in range(0, 1200, 20)])
        self.assertEqual(len(got), 3)
        self.assertGreaterEqual(min(b - a for a, b in zip(got, got[1:])), sf.APART)

    def test_calm_slides_before_numbers(self):
        self.assertEqual(self.pick([at(s, "metric_compare") for s in (300, 500, 700, 900)] + [at(s, "quote_highlight") for s in (320, 520, 720)]), [320, 520, 720])
        self.assertEqual(self.pick([at(300, "metric_compare"), at(600, "quote_highlight")]), [300, 600], "numbers only when calm ones run out")

    def test_not_near_the_title_or_subscribe_page(self):
        self.assertEqual(self.pick([at(60), at(150), at(590), at(900)], around=[(100, 107), (600, 606)]), [900])

    def test_finished_slides_with_a_tag_count(self):
        done = [at(300, tag="br", status="rendered"), at(600, tag="br", status="rendered")]
        self.assertEqual(self.pick([at(320), at(900), at(1100)], done), [1100])
        self.assertEqual(self.pick([at(900)], done + [at(1200, tag="br")]), [])

    def test_a_full_corner_moves_on_to_the_next_slide(self):
        self.assertEqual(self.pick([at(300), at(600)], corner=lambda c: "" if c["start_sec"] == 600 else "tr"), [300])

    def test_it_stops_looking_after_a_while(self):
        asked = []
        self.pick([at(s) for s in range(200, 9000, 10)], corner=lambda c: asked.append(c) or "")
        self.assertEqual(len(asked), sf.MOST * 4)

    def test_zooming_screenshots_and_graphics_over_video_never(self):
        zoom, over = at(300, "media_showcase", props={"speech": {"focus": [1]}}), at(600)
        over.pop("backdrop")
        self.assertEqual(self.pick([zoom, over]), [])

    def test_one_graphic_on_its_own_only_keeps_what_it_had(self):
        self.assertEqual(self.pick([at(300)], around=None), [])
        self.assertEqual(self.pick([at(300, tag="br")], around=None), [300])
        self.assertEqual(self.pick([at(300, tag="br")], around=None, corner=lambda c: ""), [])

    def test_no_picture_no_tag(self):
        self.face.unlink()
        self.assertEqual(self.pick([at(300, tag="br")]), [])

    def test_the_choice_is_saved_with_the_finished_slide(self):
        fresh = at(300)
        done = {**fresh, "tag": "br", "status": "rendered", "rendered_path": "x.mp4", "render_hash": mot._cue_hash(fresh)}
        self.assertEqual(mot.merge_render_results_into_motion({"cues": [fresh]}, [done])["cues"][0]["tag"], "br")
        done.pop("tag")
        self.assertNotIn("tag", mot.merge_render_results_into_motion({"cues": [{**fresh, "tag": "br"}]}, [done])["cues"][0])

    def test_title_and_subscribe_times(self):
        import json
        import clipcutter as cc

        rows = [{"kind": "title_card", "start_sec": 53, "end_sec": 57}, {"kind": "title_card", "start_sec": 1, "end_sec": 2, "enabled": False}, {"kind": "image", "start_sec": 5, "end_sec": 9}]
        for reel, times in ((False, (53.0, 57.0)), (True, (47.98, 54.0))):  # the film reel starts over the end of the hook
            with mock.patch.object(cc.title_reel, "wanted", return_value=reel):
                self.assertEqual(cc._title_times({"visuals_json": json.dumps({"placements": rows})}, []), [times])


class Stamps(Frame):
    def test_only_full_screen_slides(self):
        cues = [cue(), cue("stat_hero"), cue("checklist_overlay", transparent=True)]
        mot.apply_look(cues, look="clean")
        self.assertEqual([bool(c.get("backdrop")) for c in cues], [True, False, False])
        classic = cue()
        mot.apply_look([classic], look="classic")
        self.assertNotIn("backdrop", classic)

    def test_a_finished_slide_keeps_its_look_until_asked(self):
        c = cue(look="clean", status="rendered")
        old = mot._cue_hash(c)
        self.assertEqual(mot.apply_look([c], look="clean"), 0)
        self.assertEqual((mot._cue_hash(c), c["status"]), (old, "rendered"))
        self.assertEqual(mot.apply_look([c], {"a"}, look="clean"), 1)
        self.assertNotEqual(mot._cue_hash(c), old)
        self.assertEqual(c["status"], "planned")
        self.assertEqual(mot.apply_look([c], {"a"}, look="clean"), 0)

    def test_going_back_to_classic_takes_it_off(self):
        c = cue()
        old = mot._cue_hash(c)
        mot.apply_look([c], look="clean")
        mot.apply_look([c], look="classic")
        self.assertEqual(mot._cue_hash(c), old)

    def test_it_keeps_moving_when_stretched(self):
        self.assertEqual(mot._moving_tail_sec(cue(look="clean", backdrop="paper:1")), mot.MOTION_EXTEND_HANDLE_SEC)
        self.assertEqual(mot._moving_tail_sec(cue(look="clean")), 0.0)

    def test_a_finished_screenshot_slide_survives_a_new_plan(self):
        out = self.slide("done.mp4.png")
        fresh = cue("media_showcase", source_placement_id="p", start_sec=0, end_sec=6, props={"imagePath": ""})
        done = {**fresh, "look": "clean", "backdrop": "paper:1", "tag": "br", "rendered_path": str(out)}
        done["render_hash"] = mot._cue_hash(done)
        got = mot.weave_cues_with_framed_phase3([], [fresh], [done])[0]
        self.assertEqual((got["status"], got["backdrop"], got["tag"]), ("rendered", "paper:1", "br"))


class Cancelling(unittest.TestCase):
    def test_stopping_during_the_corner_check_is_a_stop_not_an_error(self):
        import threading

        w = mot._PersistentRemotionWorker.__new__(mot._PersistentRemotionWorker)
        w.proc = None
        stop = threading.Event()
        stop.set()
        self.assertEqual(w.render_clip({"id": "a"}, cancel_event=stop)[0], "cancelled")


if __name__ == "__main__":
    unittest.main()
