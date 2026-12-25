"""Revenue and subscribers next to the watch hours, with made-up uploads."""

import datetime as dt
import unittest
from unittest import mock

import cc_advice as ad
import cc_worth as w
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)


def up(label, ago, kind="Livestream", watch=100, rev=10, subs=10, **more):
    return {"id": f"{label}{kind}{ago}", "title": f"{label} {ago}", "ticker": label, "type": kind, "date": (TODAY - dt.timedelta(days=ago)).isoformat(),
            "watch": watch, "views": 1000, "rev": rev, "subs": subs, "sec": 600, **more}


def shows(kind="Livestream", days=115):
    """A usual show, one that brings subscribers on usual hours, and one with hours and money but few subscribers."""
    return [up(label, d + i, kind, **more) for d in range(8, days, 6) for i, (label, more) in enumerate((("OKAY", {}), ("EVEN", {}), ("SUBS", {"subs": 40}), ("HOURS", {"watch": 200, "rev": 30, "subs": 1})))]


class Worth(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        self.addCleanup(w.switch, True)

    def rows(self, vs, kind="Livestream"):
        page = w.beside_advice(ad.page(vs, TODAY, TODAY), vs, TODAY, TODAY)
        return {r["label"]: r for r in page["kinds"][kind]["rows"]}, page

    def test_it_says_what_each_show_is_good_at(self):
        r, _ = self.rows(shows())
        self.assertEqual({k: (x["say"], x["by"]["rev"]["say"], x["by"]["subs"]["say"]) for k, x in r.items()},
                         {"OKAY": ("usual", "usual", "usual"), "EVEN": ("usual", "usual", "usual"), "SUBS": ("usual", "usual", "more"), "HOURS": ("more", "more", "less")})
        self.assertEqual((r["SUBS"]["by"]["subs"]["typical"], r["OKAY"]["group"], r["SUBS"]["group"], r["HOURS"]["group"]), (40, "usual", "more", "more"))

    def test_a_stock_still_goes_by_its_watch_hours(self):
        r, _ = self.rows(shows("Video"), "Video")
        self.assertEqual((r["SUBS"]["by"]["subs"]["say"], r["SUBS"]["say"], r["SUBS"]["group"]), ("more", "usual", "usual"))

    def test_the_watch_hour_advice_stays_the_same(self):
        vs = shows()
        plain = ad.page(vs, TODAY, TODAY)
        r, page = self.rows(vs)
        for old in plain["kinds"]["Livestream"]["rows"]:
            self.assertEqual({k: r[old["label"]][k] for k in old}, old)
        w.switch(False)
        self.assertEqual(self.rows(vs)[1], {**plain, "worth": False})

    def test_one_hit_does_not_carry_a_show(self):
        vs = [v for v in shows() if v["ticker"] != "SUBS"] + [up("LUCKY", 9 + 6 * i, subs=900 if i == 1 else 9) for i in range(6)]
        self.assertEqual(self.rows(vs)[0]["LUCKY"]["by"]["subs"]["say"], "usual")

    def test_many_uploads_need_less_than_three_in_four_but_a_few_do_not(self):
        self.assertEqual(w.judge("Livestream", [2] * 35 + [0.5] * 16)[0], "more")
        self.assertEqual(w.judge("Livestream", [2] * 7 + [0.5] * 3)[0], "usual", "7 of 10 can be luck")
        self.assertEqual(w.judge("Livestream", [0.5] * 35 + [2] * 16)[0], "less")
        self.assertEqual(w.judge("Livestream", [1.05] * 40)[0], "usual", "often a little above is still usual")

    def test_what_did_not_hold_before_is_not_said(self):
        poor = {"more": {"n": 20, "right": 11}, "less": {"n": 9, "right": 9}}
        with mock.patch.object(w, "record", return_value=poor):
            r, _ = self.rows(shows())
        self.assertEqual({x["by"][k]["say"] for x in r.values() for k in w.WHAT}, {"usual"})
        self.assertEqual(r["SUBS"]["group"], "usual")

    def test_the_replay_only_knows_what_came_before(self):
        rec = w.record(shows(), "Livestream", "subs", TODAY, TODAY)
        self.assertEqual(rec["more"]["n"], rec["more"]["right"])
        self.assertGreater(rec["more"]["n"], 5)
        turned = [{**v, "subs": 1} if v["ticker"] == "SUBS" and v["date"] > "2026-12-01" else v for v in shows()]
        self.assertLess(w.record(turned, "Livestream", "subs", TODAY, TODAY)["more"]["right"], rec["more"]["n"])

    def test_missing_and_early_numbers_do_not_count(self):
        vs = shows()
        n = w.labels(vs, "Livestream", "rev", TODAY, TODAY)["OKAY"]["n"]
        self.assertEqual(w.labels(vs + [up("OKAY", 30, rev=None), up("OKAY", 3, rev=0)], "Livestream", "rev", TODAY, TODAY)["OKAY"]["n"], n, "revenue comes in late")
        self.assertEqual(w.labels(vs + [up("OKAY", 3)], "Livestream", "subs", TODAY, TODAY)["OKAY"]["n"], n + 1)
        self.assertEqual(w.labels([{**v, "subs": 0} for v in vs], "Livestream", "subs", TODAY, TODAY), {}, "no usual to compare with")
        r, _ = self.rows([{**v, "rev": None, "subs": None} for v in vs])
        self.assertEqual((r["HOURS"]["by"], r["HOURS"]["group"]), ({"rev": None, "subs": None}, "more"))

    def test_moves_get_what_the_others_say(self):
        vs = [up("AAA", 10 + 7 * i, "Video", watch=50 if i < 3 else 100, rev=5 if i < 3 else 10, subs=9, views=900 if i < 3 else 1000) for i in range(7)] + shows("Video", 60)
        moves = [{"kind": "hold", "ticker": "AAA"}, {"kind": "due", "ticker": "HOURS"}, {"kind": "interview"}]
        w.beside_moves(moves, vs, TODAY, TODAY)
        self.assertEqual(moves[0]["fell"], {"rev": 0.5, "subs": 1, "views": 0.9})
        self.assertEqual(moves[1]["also"]["subs"]["above"], 0)
        self.assertEqual(moves[2], {"kind": "interview"})
        old = [{**v, "date": (dt.date.fromisoformat(v["date"]) - dt.timedelta(days=90)).isoformat()} for v in vs if v["ticker"] == "AAA"]
        w.beside_moves(moves[:1], old, TODAY, TODAY)
        self.assertNotIn("views", moves[0]["fell"], "views were counted differently then")
        w.switch(False)
        off = [{"kind": "hold", "ticker": "AAA"}]
        w.beside_moves(off, vs, TODAY, TODAY)
        self.assertEqual(off, [{"kind": "hold", "ticker": "AAA"}])

    def test_the_page_and_its_switch(self):
        web = cc.app.test_client()
        with mock.patch.object(cc.numbers, "videos", return_value=shows()), mock.patch.object(cc.numbers, "taken", return_value=TODAY), \
                mock.patch.object(cc.news, "now_et", return_value=dt.datetime(2026, 12, 25, 12)):
            self.assertTrue(web.get("/api/channel/advice").get_json()["worth"])
            off = web.post("/api/channel/advice", json={"worth": False}).get_json()
            self.assertEqual((off["worth"], "by" in off["kinds"]["Livestream"]["rows"][0]), (False, False))
            self.assertFalse(web.get("/api/channel/advice").get_json()["worth"])
            self.assertEqual(web.post("/api/channel/advice", json={}).status_code, 400)
            self.assertTrue(web.post("/api/channel/advice", json={"worth": True}).get_json()["worth"])


if __name__ == "__main__":
    unittest.main()
