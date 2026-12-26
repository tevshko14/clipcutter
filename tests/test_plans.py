"""The monthly series and earnings in Next moves, with made-up uploads."""

import datetime as dt
import json
import unittest
from unittest import mock

import cc_plans as pl

D = dt.date.fromisoformat


def up(title, date, ticker="GOOD", kind="Video", watch=100):
    return {"id": title + date, "title": title, "ticker": ticker, "type": kind, "date": date, "watch": watch}


FIVE = [up(f"FIVE STOCKS I'm BUYING NOW ({m} 2026)", d, "5 STOCKS") for m, d in (("SEPT.", "2026-08-25"), ("OCT.", "2026-09-29"), ("NOV.", "2026-10-27"), ("DEC.", "2026-12-01"))]
CARD = {"id": "c", "ticker": "5 STOCKS", "title": "5 stocks Jan", "day": D("2026-12-27")}


class Series(unittest.TestCase):
    def on(self, day, vs=FIVE, new=(), cards=()):
        return pl.five_stocks([v for v in vs if v["date"] <= day], new, cards, D(day))

    def test_the_last_week_of_the_month(self):
        p = self.on("2026-12-25")
        self.assertEqual((p["key"], p["title"], p["from"], p["to"]), ("series:five:2027-01", "FIVE STOCKS I'm BUYING NOW (JAN. 2027)", "2026-12-25", "2026-12-31"))
        self.assertIsNone(self.on("2026-12-10"), "too early")
        self.assertEqual(self.on("2026-12-18")["date"], "2026-12-25", "a week ahead, for the first day of that week")

    def test_out_means_done_also_on_the_first(self):
        self.assertIsNone(self.on("2026-10-28"))
        self.assertIsNone(self.on("2026-12-02"))
        self.assertIsNone(self.on("2026-12-28", new=[{"title": "FIVE STOCKS I'm BUYING NOW (JAN. 2027)", "date": "2026-12-27", "ticker": "5 STOCKS"}]))

    def test_a_late_one_is_still_for_this_month(self):
        self.assertEqual(self.on("2026-12-01", FIVE[:3])["key"], "series:five:2026-12")
        self.assertEqual(self.on("2027-01-02")["key"], "series:five:2027-01")

    def test_his_card_is_found(self):
        self.assertEqual(self.on("2026-12-25", cards=[CARD])["card"], {"id": "c", "title": "5 stocks Jan", "date": "2026-12-27"})
        self.assertIsNone(self.on("2026-12-25", cards=[{**CARD, "ticker": "GOOD", "title": "GOOD video"}])["card"])

    def test_no_series_or_one_he_stopped(self):
        self.assertIsNone(self.on("2026-12-25", FIVE[2:]))
        self.assertIsNone(self.on("2027-05-28"))


class Dates(unittest.TestCase):
    def quote(self, symbol="GOOD", date="01/28/2027(est)", when="B", company="Good Technologies Inc"):
        return {"FormattedQuoteResult": {"FormattedQuote": [{"symbol": symbol, "name": company, "EventData": {"next_earnings_date": date, "announce_time": when}}, {"symbol": "NONE", "EventData": {}}, {"symbol": "ODD"}]}}

    def test_an_estimate_is_not_a_date(self):
        self.assertEqual(pl.read_dates(self.quote()), {"GOOD": {"date": "2027-01-28", "sure": False, "when": "", "name": "Good"}})
        self.assertEqual(pl.read_dates(self.quote(date="01/28/2027"))["GOOD"], {"date": "2027-01-28", "sure": True, "when": "before", "name": "Good"})
        self.assertEqual(pl.read_dates({}), {})

    def test_company_names(self):
        self.assertEqual([pl.short(n) for n in ("SoFi Technologies Inc", "Nebius Group NV", "Amazon.com Inc", "ServiceNow, Inc.", "Rocket Lab Corp", "CoreWeave")], ["SoFi", "Nebius", "Amazon", "ServiceNow", "Rocket Lab", "CoreWeave"])

    def test_the_report_that_just_was_is_kept(self):
        old = {"GOOD": {"date": "2027-01-28"}}
        self.assertEqual(pl.join(old, {"GOOD": {"date": "2027-04-28"}})["GOOD"]["past"], "2027-01-28")
        self.assertEqual(pl.join(old, {"GOOD": {"date": "2027-02-02"}})["GOOD"]["past"], "", "only moved")

    def test_no_answer_keeps_the_dates_and_asks_once_a_day(self):
        store, asked = {}, []
        def state(name, value=None):
            if value is not None:
                store[name] = value
            return store.get(name, "")
        def fetch(stocks):
            asked.append(stocks)
            if len(asked) > 1:
                raise OSError("no answer")
            return {"GOOD": {"date": "2027-01-28"}}
        with mock.patch.object(pl.numbers, "_state", state), mock.patch.object(pl, "_fetch", fetch), mock.patch("builtins.print"):
            for day in ("2026-12-25", "2026-12-25", "2026-12-26", "2026-12-26"):
                pl.refresh(["GOOD"], D(day))
            self.assertEqual((len(asked), json.loads(store["earnings_dates"])["dates"]["GOOD"]["date"]), (2, "2027-01-28"))
            self.assertEqual(pl.dates(["GOOD"], D("2026-12-26"))[1], False)


class Earnings(unittest.TestCase):
    past = [up("This could BREAK Good Q3 Earnings", "2026-10-24", watch=10), up("LIVE: GOOD Q3 EARNINGS CALL", "2026-10-27", "POWER HOUR", "Livestream", 20), up("Good CRUSHED Earnings", "2026-10-29", watch=30)]

    def page(self, day, vs=None, new=(), cards=(), date="2027-01-28", **more):
        known = {"GOOD": {"date": date, "sure": False, "when": "", "name": "Good Bank", **more}}
        with mock.patch.object(pl, "dates", lambda stocks, today: (known, False)):
            return pl.page(vs or self.past, list(new), list(cards), D(day))["list"]

    def test_three_uploads_from_one_report(self):
        e, = self.page("2026-12-25")
        self.assertEqual([(s["step"], s["date"], s["title"]) for s in e["steps"]], [("before", "2027-01-25", "Good Bank Q4 Earnings: My Predictions"), ("stream", "2027-01-28", "LIVE: GOOD BANK Q4 EARNINGS CALL & RESULTS"), ("after", "2027-01-29", "What You MISSED About Good Bank Q4 Earnings")])
        self.assertEqual((e["now"], e["next"], {k: v["watch"] for k, v in e["last"].items()}), (False, "before", {"before": 10, "stream": 20, "after": 30}))
        self.assertEqual(self.page("2026-12-01"), [], "too far off")

    def test_it_moves_on_with_what_is_out(self):
        self.assertEqual([(e["now"], e["next"]) for e in self.page("2027-01-19")], [(True, "before")])
        said = up("My Good Earnings Predictions", "2027-01-24")
        self.assertEqual([e["next"] for e in self.page("2027-01-25", self.past + [said])], ["stream"])
        self.assertEqual([e["next"] for e in self.page("2027-01-25", new=[said])], ["stream"], "also before it has numbers")
        self.assertEqual([e["next"] for e in self.page("2027-01-31")], ["after"])
        self.assertEqual(self.page("2027-02-05"), [], "over")
        self.assertEqual([e["next"] for e in self.page("2027-01-29", date="2027-04-28", past="2027-01-28")], ["after"], "the service is at the next one already")

    def test_only_a_card_about_it_counts_as_planned(self):
        card = {"id": "c", "ticker": "GOOD", "title": "Good earnings preview", "date": "2027-01-24"}
        self.assertEqual([s["card"] and s["card"]["id"] for s in self.page("2026-12-25", cards=[card])[0]["steps"]], ["c", None, None])
        self.assertIsNone(self.page("2026-12-25", cards=[{**card, "title": "Good buys a bank"}])[0]["steps"][0]["card"])

    def test_only_stocks_he_covers(self):
        self.assertEqual(self.page("2026-12-25", [up("One GOOD video", "2026-12-01")]), [])
        self.assertEqual(len(self.page("2026-12-25", [up("A", "2026-12-01"), up("B", "2026-11-01")])), 1)
        self.assertEqual(len(self.page("2026-12-25", [up("LIVE: GOOD EARNINGS", "2026-10-27", "POWER HOUR", "Livestream")])), 1)

    def test_no_quarter_without_one_in_his_titles(self):
        self.assertEqual(self.page("2026-12-25", [up("A", "2026-12-01"), up("B", "2026-11-01")])[0]["steps"][0]["title"], "Good Bank Earnings: My Predictions")


if __name__ == "__main__":
    unittest.main()
