"""Why a video did what it did, with a made-up channel."""

import datetime as dt
import json
import unittest
from unittest import mock

import cc_review as rv
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)


def up(ago, imp=1000, ctr=5.0, minutes=4.0, sec=600, ticker="OKAY", title="", kind="Video"):
    views = imp * ctr / 100
    return {"id": f"{ticker}{ago}", "title": title or f"{ticker} {ago}", "ticker": ticker, "type": kind, "date": (TODAY - dt.timedelta(days=ago)).isoformat(),
            "sec": sec, "imp": imp, "ctr": ctr, "views": views, "watch": views * minutes / 60, "subs": 1, "rev": 1.0}


def usual(n=20):
    return [up(10 + 2 * i, imp=1000 + i % 3, minutes=4 * (1 + (i % 2) / 2), sec=600 * (1 + (i % 2) / 2)) for i in range(n)]


class Review(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True

    def one(self, *extra):
        return {v["id"]: v for v in rv.page(usual() + list(extra), TODAY, TODAY)["videos"]}

    def test_the_weak_part_is_named(self):
        got = self.one(up(11, ctr=2, ticker="CLICK"), up(13, minutes=1.5, ticker="LEFT"), up(15, imp=300, ticker="SHOWN"), up(17, imp=300, ctr=2, minutes=1.5, ticker="ALL"), up(19, imp=3000, ticker="HIT"), up(21, ticker="SAME"))
        self.assertEqual({k: (got[k]["how"], got[k]["why"]) for k in ("CLICK11", "LEFT13", "SHOWN15", "ALL17", "HIT19", "SAME21")},
                         {"CLICK11": ("poor", ["clicked"]), "LEFT13": ("poor", ["stayed"]), "SHOWN15": ("poor", ["shown"]), "ALL17": ("poor", ["clicked", "stayed"]), "HIT19": ("good", ["shown"]), "SAME21": ("usual", [])})

    def test_a_long_video_is_not_praised_for_its_length(self):
        got = self.one(up(11, minutes=8, sec=1200, ticker="LONG"), up(13, minutes=2, sec=300, ticker="BRIEF"))
        self.assertEqual([round(got[k]["times"]["stayed"], 1) for k in ("LONG11", "BRIEF13")], [1.0, 1.0])

    def test_only_settled_videos_count(self):
        d = rv.page(usual() + [up(3), up(6), up(7, ticker="WEEK"), up(12, kind="Livestream", ticker="SHOW"), up(200, ticker="OLD")], TODAY, TODAY)
        ids = {v["id"] for v in d["videos"]}
        self.assertEqual((d["new"], "WEEK7" in ids, "SHOW12" in ids, "OLD200" in ids, len(ids)), (2, True, False, False, 21))
        self.assertEqual(rv.page(usual(5), TODAY, TODAY)["videos"], [], "too few to have a usual one")

    def test_the_better_one_is_about_the_same_stock(self):
        got = self.one(up(11, ctr=2, ticker="MU"), up(14, ctr=6, ticker="MU"), up(16, ctr=9, ticker="OTHER"), up(18, ctr=2, ticker="ALONE"))
        self.assertEqual((got["MU11"]["best"]["id"], got["MU11"]["best"]["for"], got["ALONE18"]["best"], got["MU14"]["best"]), ("MU14", "clicked", None, None))

    def test_a_title_habit_has_to_be_more_than_luck(self):
        plain = [up(8 + i, ctr=5 + (i % 3) / 10, title="Buy this now" if i % 4 else "Buy it now?") for i in range(60)]
        mine = [{**v, "title": "Why I sold", "ctr": v["ctr"] * 1.5, "id": v["id"] + "m"} for v in plain[:15]]
        d = rv.page(plain + mine, TODAY, TODAY)["habits"]
        self.assertIn("I or my", [h["name"] for h in d["clear"]])
        same = rv.page(plain, TODAY, TODAY)["habits"]
        self.assertEqual((same["clear"], "a question mark" in same["unclear"]), ([], True))

    def test_the_opening_is_what_was_kept(self):
        word = lambda t, at: {"word": " " + t, "start": at, "end": at + .3}
        units = [{"uid": 0, "words": [word("Cut", 1), word("Micron", 5), word("fell.", 6)]}, {"uid": 1, "words": [word("Late", 50)]}]
        clips = [{"src_start": 4, "src_end": 8, "tl_start": 0, "tl_end": 4, "unit_ids": [0]}, {"src_start": 20, "src_end": 136, "tl_start": 4, "tl_end": 120, "unit_ids": [1]}]
        d = rv.opening({"clips": clips, "kept_duration": 120}, {"units": units}, {"placements": [{"start_sec": 6}, {"start_sec": 12}, {"start_sec": 7, "enabled": False}]}, {"cues": [{"start_sec": 30, "enabled": True}, {"start_sec": 90, "enabled": True}]})
        self.assertEqual(d, {"words": "Micron fell.", "first": 2, "early": 2, "per_minute": 1.5})
        self.assertIsNone(rv.opening({}, {}, {}, {}))

    def test_the_pages(self):
        web = cc.app.test_client()
        with mock.patch.object(cc.numbers, "videos", return_value=usual()), mock.patch.object(cc.numbers, "taken", return_value=TODAY), \
                mock.patch.object(cc.news, "now_et", return_value=dt.datetime(2026, 12, 25, 9, tzinfo=cc.news.ET)):
            d = web.get("/api/channel/review").get_json()
            self.assertEqual((d["ok"], len(d["videos"]), d["videos"][0]["id"]), (True, 20, "OKAY10"))
            one = web.get("/api/channel/review/OKAY10").get_json()
        self.assertEqual((one["ok"], one["made"], one["usual"]["early"]), (True, None, None))
        with mock.patch.object(cc.numbers, "videos", return_value=[]):
            self.assertEqual(web.get("/api/channel/review").get_json()["videos"], [])
            self.assertEqual(web.get("/api/channel/review?kind=Podcast").status_code, 400)
        json.dumps(d)

    def test_livestreams_are_held_next_to_livestreams(self):
        vs = usual() + [up(8 + i, imp=500 + i, ctr=8, minutes=10 * (1 + i % 3), sec=3600 * (1 + i % 3), ticker="SHOW", kind="Livestream") for i in range(36)] + [up(12, imp=500, ctr=8, minutes=5, sec=3600, ticker="DULL", kind="Livestream")]
        d = rv.page(vs, TODAY, TODAY, "Livestream")
        got = {v["id"]: v for v in d["videos"]}
        self.assertEqual((len(got), got["DULL12"]["how"], got["DULL12"]["why"]), (37, "poor", ["stayed"]))
        self.assertEqual({v["why"][0] for v in d["videos"] if v["sec"] == 10800}, {"sec"}, "it did well because it ran longer, and the page says so")
        self.assertAlmostEqual(d["live"]["double"], 2, delta=.15)
        self.assertEqual(([r["name"] for r in d["live"]["rows"]], d["live"]["clear"]), (["1 to 2 hours", "2 to 3 hours", "3 hours or more"], []))

    def test_an_earnings_hour_has_to_bring_clearly_more(self):
        base = [up(8 + 2 * i, imp=500 + 5 * (i % 4), minutes=10, sec=3600, ticker="SHOW", kind="Livestream") for i in range(40)]
        more = [up(9 + 2 * i, imp=900 + 5 * (i % 4), minutes=10, sec=3600, ticker="SHOW", title="LIVE: earnings", kind="Livestream") for i in range(12)]
        self.assertEqual([c["name"] for c in rv.page(base + more, TODAY, TODAY, "Livestream")["live"]["clear"] if c["times"] > 1.4], ["earnings"])

    def test_figures_are_left_for_the_page_to_round(self):
        v = self.one(up(12, imp=1248, ticker="FINE"))["FINE12"]
        self.assertAlmostEqual(v["times"]["shown"], 1248 / 1001, places=3)

    def test_newer_uploads_are_in_the_list_without_a_verdict(self):
        fresh = up(2, imp=500, ctr=8, minutes=10, ticker="FRESH")
        d = rv.page(usual() + [fresh, dict(up(1, ticker="ZERO"), views=0, watch=0)], TODAY, TODAY)
        self.assertEqual([(w["id"], w["new"], "times" in w) for w in d["waiting"]], [("ZERO1", True, False), ("FRESH2", True, False)])
        self.assertIsNone(d["waiting"][0]["is"]["stayed"])
        self.assertEqual(len(d["videos"]) + len(d["waiting"]), d["total"]["n"])

    def test_the_days_of_the_week_get_one_name(self):
        shows = lambda best: [up(8 + i, imp=500 + 5 * (i % 4), minutes=20 if (TODAY - dt.timedelta(days=8 + i)).weekday() == best else 10, sec=3600, ticker="SHOW", kind="Livestream") for i in range(84)]
        same, monday = (rv.page(shows(b), TODAY, TODAY, "Livestream")["live"] for b in (None, 0))
        self.assertEqual((same["clear"], same["unclear"]), ([], ["the day of the week"]))
        self.assertIn(("Mondays", 2.0), [(c["name"], round(c["times"], 1)) for c in monday["clear"]])

    def test_shorts_are_judged_on_views(self):
        shorts = [up(8 + i, imp=0, ctr=0, minutes=.5, sec=60, kind="Short", ticker="S") for i in range(12)]
        for i, s in enumerate(shorts):
            s.update(views=1000 + i, watch=(1000 + i) * .5 / 60)
        shorts[3].update(views=300, watch=300 * .2 / 60)
        shorts[5].update(views=3000, watch=3000 * .5 / 60)
        d = rv.page(usual() + shorts, TODAY, TODAY, "Short")
        got = {v["id"]: (v["how"], v["why"], list(v["times"])) for v in d["videos"]}
        self.assertEqual((got["S11"], got["S13"], got["S8"][:2]), (("poor", ["stayed"], ["watch", "shown", "stayed"]), ("good", ["shown"], ["watch", "shown", "stayed"]), ("usual", [])))
        self.assertEqual((d["total"]["n"], d["live"], d["habits"]["clear"]), (12, None, []))
        few = rv.page(usual() + shorts[:5], TODAY, TODAY, "Short")
        self.assertEqual([(w["id"], w["new"], w["is"]["shown"]) for w in few["waiting"]][:2], [("S8", False, 1000), ("S9", False, 1001)])
        self.assertEqual((few["videos"], few["settled"], few["needed"], few["total"]["n"]), ([], 5, 9, 5))


if __name__ == "__main__":
    unittest.main()
