"""His rule: every video has the title card and the subscribe clip, and an export without one never opens DaVinci."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cc_must_have as must
import cc_subscribe as sub
import cc_title_reel as reel
import clipcutter as cc


def said(*lines, start=0.0, step=0.5):
    out, t = [], start
    for i, text in enumerate(lines):
        words = [{"word": w, "start": round(t + n * step, 3), "end": round(t + (n + 1) * step, 3)} for n, w in enumerate(text.split())]
        out.append({"uid": i, "text": text, "start": t, "end": words[-1]["end"], "keep": True, "words": words})
        t = words[-1]["end"] + 0.4
    return out


STORY = [f"Sentence number {i} is about a made up company and how it is doing this quarter." for i in range(60)]
CFG = {"title_style": "reel"}


def timeline(path, *files):
    assets = "".join(f'<asset id="a{i}"><media-rep src="file://{f}"/></asset>' for i, f in enumerate(files))
    clips = "".join(f'<asset-clip ref="a{i}"/>' for i in range(len(files)))
    Path(path).write_text(f"<fcpxml><resources>{assets}<asset id='spare'><media-rep src='file:///x/titlecard_subscribe_page_0.mp4'/></asset></resources><spine>{clips}</spine></fcpxml>")
    return str(path)


@unittest.skipUnless(reel.ready() and sub.ready(), "the title and subscribe pictures live on his Mac")
class EveryVideo(unittest.TestCase):
    def both(self, units, visuals=None, cfg=CFG):
        v = sub.apply(reel.apply(visuals if visuals is not None else {}, cfg, units), units, cfg)
        return [next(iter(must.rows(v["placements"], w)), None) for w in (must.TITLE, must.SUBSCRIBE)]

    def test_without_any_of_his_lines_both_are_there_as_a_guess(self):
        units = said(*STORY)
        title, page = self.both(units)
        self.assertTrue(title["guessed"] and page["guessed"])
        self.assertIn("best guess", title["note"])
        self.assertTrue(25 < title["split_sec"] < 120)
        self.assertIn(title["split_sec"], [u["end"] for u in units], "between two sentences")
        self.assertGreater(page["sub_sec"], title["split_sec"] + sub.LEAD)

    def test_his_line_in_other_words_is_still_his_line(self):
        for ask in ("But first hit subscribe and turn on the notifications so you don't miss it.", "So subscribe if you like this kind of video."):
            units = said(*STORY[:6], "Okay, let's get into the content.", ask, *STORY[6:])
            title, page = self.both(units)
            at = next(w["start"] for w in units[7]["words"] if w["word"] == "subscribe")
            self.assertEqual((page["sub_sec"], page.get("guessed")), (at, None))
            self.assertLess(title["split_sec"], at)

    def test_he_only_asks_to_subscribe_so_the_title_goes_right_before(self):
        units = said(*STORY[:6], "If you're not already subscribed, subscribe and hit the bell.", *STORY[6:])
        self.assertEqual(self.both(units)[0]["split_sec"], units[5]["end"])

    def test_a_lost_title_comes_back_and_a_hidden_one_stays_hidden(self):
        units = said(*STORY)
        self.assertTrue(self.both(units, {"placements": [{"id": "s", "kind": "slide", "start_sec": 1.0}]})[0]["enabled"])
        v = {"placements": []}
        for p in self.both(units, v):
            p["enabled"] = False
        self.assertEqual([p["enabled"] for p in self.both(units, v)], [False, False])

    def test_a_short_recording_is_left_alone(self):
        self.assertEqual(self.both(said(*STORY[:10])), [None, None])
        self.assertEqual(must.missing([], said(*STORY[:10]), {}), [])


class NoRoom(unittest.TestCase):
    def test_it_plays_in_the_next_stretch_that_fits(self):
        clips, runs = [(0, 600, 0), (900, 1000, 700), (1000, 2000, 1200)], [(0, 600), (700, 800), (1200, 2200)]
        spot = sub.plan(clips, runs, 30.0, 19.8, 20.5)  # its sentence ends at once
        self.assertEqual((spot["start"], bool(spot["moved"])), (1200, True))
        self.assertLessEqual(spot["start"] + spot["frames"], 2200)
        self.assertNotIn("error", sub.plan(clips, runs, 30.0, 25.0, 26.0), "its sentence was cut")
        self.assertIn("error", sub.plan([(0, 100, 0)], [(0, 100)], 30.0, 1.0, 2.0))


class WhatIsMissing(unittest.TestCase):
    def test_only_what_plays_in_the_file_counts(self):
        units, rows = said(*STORY), [{"kind": "title_card", "file_path": "/x/my card.mp4"}, {"kind": "subscribe_page"}]
        with tempfile.TemporaryDirectory() as d:
            what = lambda *f, r=rows: [g["what"] for g in must.missing(r, units, {}, xml=timeline(Path(d) / "a.fcpxml", *f))]  # noqa: E731
            self.assertEqual(what("/x/titlecard_film_reel_1.mp4", "/x/titlecard_subscribe_page_1.mp4"), [])
            self.assertEqual(what("/x/my%20card.mp4", "/x/titlecard_subscribe_page_1.mp4"), [], "his own title card is a title card")
            self.assertEqual(what("/x/titlecard_film_reel_1.mp4"), [must.SUBSCRIBE], "a file nobody uses doesn't count")
            self.assertEqual(what("/x/talk.mp4"), [must.TITLE, must.SUBSCRIBE])

    def test_it_says_why(self):
        units = said(*STORY)
        rows = [{"kind": "title_card", "enabled": False}, {"kind": "subscribe_page", "enabled": False}]
        self.assertEqual([g["why"] for g in must.missing(rows, units, {})], ["it's hidden in this video"] * 2)
        self.assertIn("Settings", must.missing(rows[:1], units, {"subscribe_page": False})[1]["why"])


@unittest.skipUnless(reel.ready() and sub.ready(), "the title and subscribe pictures live on his Mac")
class TheExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.job = Path(tmp.name), f"must{time.time_ns()}"
        video = self.dir / "talk.mp4"
        video.write_bytes(b"x")
        visuals = sub.apply(reel.apply({}, CFG, said(*STORY)), said(*STORY), CFG)
        with cc.with_db() as c:
            c.execute(
                "INSERT INTO roughcut_jobs (id, video_path, video_filename, status, analysis_json, timeline_json, video_info_json, visuals_json, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (self.job, str(video), "talk.mp4", "ready", json.dumps({"units": said(*STORY)}), json.dumps({"clips": []}), json.dumps({"fps": 30.0, "duration": 600.0}), json.dumps(visuals), "2026-12-28"))
            c.commit()
        self.opened = mock.Mock(return_value={"opened": True})
        self.files = ["/x/titlecard_film_reel_1.mp4", "/x/titlecard_subscribe_page_1.mp4"]
        for obj, name, value in ((cc.rc, "export_fcpxml", self.write), (cc.rc, "export_srt", mock.Mock()), (cc, "_open_in_davinci_resolve", self.opened),
                                 (cc.color_eng, "render_graded_video_if_needed", lambda v, *a, **k: v), (cc.loudness, "copy_of", lambda v: v),
                                 (cc.loudness, "check", lambda v: {}), (cc.loudness, "plan", lambda v: {"gain": 0.0}),
                                 (cc.pipe, "sync_stage_everywhere", lambda *a, **k: {}), (cc, "_find_or_create_producer_for_roughcut", lambda *a: None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, src, info, tl, out, **k):
        self.addCleanup(lambda: Path(out).unlink(missing_ok=True))
        titles = [p for p in k["visuals"] if p.get("reel") and p.get("enabled")]
        if titles:  # the export asks for the title before it writes the file
            with mock.patch.object(cc.title_reel, "make", lambda *a: "/x/titlecard_film_reel_1.mp4"):
                k["make_title"]([])
        return timeline(out, *self.files)

    def go(self, **more):
        return cc._run_roughcut_export_core(self.job, {"mode": "prevet_multitrack", "auto_publish_kit": False, **more})

    def hide(self, kind):
        with cc.with_db() as c:
            v = json.loads(c.execute("SELECT visuals_json FROM roughcut_jobs WHERE id = ?", (self.job,)).fetchone()[0])
            next(p for p in v["placements"] if p["kind"] == kind)["enabled"] = False
            c.execute("UPDATE roughcut_jobs SET visuals_json = ? WHERE id = ?", (json.dumps(v), self.job))
            c.commit()

    def test_with_both_it_opens(self):
        res, code = self.go()
        self.assertEqual((code, res["both_in"]), (200, True), res)
        self.opened.assert_called_once()

    def test_one_that_never_made_it_into_the_file_stops_it(self):
        self.files.pop()
        res, code = self.go()
        self.assertEqual((code, [g["what"] for g in res["missing"]]), (409, [must.SUBSCRIBE]))
        self.opened.assert_not_called()
        self.assertEqual(self.go(without_both=True)[1], 200, "his word is enough")

    def test_a_hidden_one_is_asked_about_and_one_click_puts_it_back(self):
        self.hide(sub.KIND)
        res, code = self.go()
        self.assertEqual((code, res["missing"][0]["why"]), (409, "it's hidden in this video"))
        self.opened.assert_not_called()
        self.assertEqual(self.go(put_both_in=True)[1], 200)
        self.assertEqual(self.go()[1], 200, "and it stays back")

    def test_deleting_one_only_hides_it(self):
        with mock.patch.dict(cc.app.config, TESTING=True):
            r = cc.app.test_client().put(f"/api/roughcut/jobs/{self.job}/visuals", json={"action": "delete", "id": sub.KIND})
        rows = must.rows(r.get_json()["visuals"]["placements"], must.SUBSCRIBE)
        self.assertEqual([p["enabled"] for p in rows], [False])


if __name__ == "__main__":
    unittest.main()
