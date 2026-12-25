"""What to make next: the news against made-up channel numbers."""

import datetime as dt
import unittest
from unittest import mock

import cc_channel as ch
import clipcutter as cc

TODAY = dt.date(2026, 12, 24)


def video(ticker, views, ago, title="A video"):
    return {"id": f"{ticker}{ago}", "title": title, "ticker": ticker, "date": TODAY - dt.timedelta(days=ago), "type": "Video", "views": views, "watch": views / 20, "subs": 10, "ctr": 6.0}


def saved():
    return [{**v, "date": v["date"].isoformat()} for v in VIDEOS]


def story(i, rank, *tickers):
    return {"id": i, "rank": rank, "tickers": list(tickers), "headline": i, "project_id": ""}


VIDEOS = [video("GOOD", 20000, d) for d in (30, 40, 50, 60, 70)] + [video("OKAY", 10000, d) for d in (31, 41, 51, 61, 71)] + [video("POOR", 3000, d) for d in (32, 42, 52, 62, 72)]


class ChannelTests(unittest.TestCase):
    def view(self, *stories, cards=(), videos=VIDEOS):
        return ch.overview(videos, list(cards), {"stories": list(stories)}, TODAY)

    def picks(self, *stories, **more):
        return [p["record"]["ticker"] for p in self.view(*stories, **more)["picks"]]

    def test_a_stock_that_does_well_beats_bigger_news_on_one_that_does_not(self):
        self.assertEqual(self.picks(story("a", 9, "OKAY"), story("b", 8, "GOOD"), story("c", 10, "POOR"), story("d", 4, "MU")), ["GOOD", "OKAY"])

    def test_one_idea_per_stock_and_per_story_five_at_most(self):
        self.assertEqual([p["story"] for p in self.view(story("a", 7, "GOOD"), story("b", 9, "GOOD"), story("c", 6, "GOOD", "OKAY"))["picks"]], ["b", "c"])
        self.assertEqual(len(self.picks(*(story(t, 8, t) for t in ("AA", "BB", "CC", "DD", "EE", "FF", "GG")))), 5)

    def test_a_stock_just_covered_waits_and_so_does_one_never_covered(self):
        yesterday = {"ticker": "GOOD", "title": "x", "published": TODAY - dt.timedelta(days=1)}
        self.assertEqual(self.picks(story("a", 8, "GOOD"), story("b", 8, "OKAY"), cards=[yesterday]), ["OKAY", "GOOD"])
        self.assertEqual(self.picks(story("a", 9, "NEVER"), story("b", 8, "OKAY")), ["OKAY", "NEVER"])

    def test_the_second_stock_in_a_video_counts_as_covered(self):
        o = self.view(story("a", 8, "GOOD"), cards=[{"ticker": "OKAY", "also": ["GOOD", "Urgent"], "title": "Both", "published": TODAY - dt.timedelta(days=2)}])
        self.assertEqual((o["picks"][0]["record"]["days"], o["picks"][0]["record"]["last_title"], o["waiting"]), (2, "Both", 1))

    def test_a_good_stock_without_a_video_for_a_week_is_quiet(self):
        self.assertEqual([q["record"]["ticker"] for q in self.view()["quiet"]], ["GOOD", "OKAY"])
        self.assertEqual([q["record"]["ticker"] for q in self.view(story("a", 8, "GOOD"))["quiet"]], ["OKAY"])
        fresh = {"ticker": "GOOD", "title": "x", "published": TODAY - dt.timedelta(days=3)}
        self.assertEqual([q["record"]["ticker"] for q in self.view(cards=[fresh])["quiet"]], ["OKAY"])

    def test_few_videos_borrow_from_the_year_or_say_little(self):
        rare = VIDEOS + [video("RARE", 9000, 20), video("RARE", 9000, 200), video("RARE", 9000, 300)]
        with mock.patch.object(ch.advice, "VIEW_SHIFT_DATE", dt.datetime(2020, 1, 1)):
            r = self.view(story("a", 8, "RARE"), videos=rare)["picks"][0]["record"]
        self.assertEqual((r["videos"], r["months"], r["level"]), (3, 12, "early"))
        r = self.view(story("a", 8, "RARE"), videos=rare)["picks"][0]["record"]
        self.assertEqual((r["videos"], r["level"]), (1, "new"), "views counted the old way are never borrowed")
        self.assertEqual(self.view(story("a", 8, "NEVER"))["picks"][0]["record"]["level"], "new")

    def test_views_counted_the_old_way_and_brand_new_videos_stay_out(self):
        shift = (TODAY - ch.VIEW_SHIFT_DATE.date()).days
        more = [video("GOOD", 90000, shift + 1), video("GOOD", 90000, shift + 9), video("GOOD", 100, 2, "Just out")]
        o = self.view(videos=VIDEOS + more)
        good = next(s for s in o["stocks"] if s["ticker"] == "GOOD")
        self.assertEqual((good["videos"], good["typical"], good["days"], o["usual"], o["since"]), (5, 1000, 2, self.view()["usual"], "2026-08-27"))
        self.assertEqual([(v["title"], v["early"]) for v in o["recent"][:2]], [("Just out", True), ("A video", False)])
        self.assertEqual(self.view(videos=VIDEOS + [video("GOOD", 90000, shift)])["stocks"][0]["videos"], 6, "the first day counts")
        late = ch.overview(VIDEOS, [], {"stories": []}, TODAY, read=TODAY - dt.timedelta(days=30))
        self.assertEqual({s["ticker"]: s["videos"] for s in late["stocks"]}, {"GOOD": 4, "OKAY": 4, "POOR": 4}, "older numbers settle later")

    def test_a_few_weak_videos_do_not_rule_a_stock_out(self):
        few = [v for v in VIDEOS if v["ticker"] != "POOR"] + [video("POOR", 3000, d) for d in (32, 42, 52)]
        o = self.view(story("a", 8, "POOR"), videos=few)
        self.assertEqual([(p["record"]["ticker"], p["record"]["level"]) for p in o["picks"]], [("POOR", "early")])
        self.assertLess(o["picks"][0]["score"], 5, "it still counts for less")

    def test_market_funds_are_the_economy(self):
        self.assertEqual(self.picks(story("a", 8, "SPY", "QQQ")), ["MACRO"])

    def test_nothing_yet(self):
        o = self.view(videos=[])
        self.assertEqual((o["usual"], o["through"], o["picks"], o["quiet"], o["stocks"], o["recent"]), (0, "", [], [], [], []))

    def test_the_page_has_every_story_it_names(self):
        cc.init_db()
        cc.app.config["TESTING"] = True
        news = {"stories": [story("a", 8, "GOOD")]}
        with mock.patch.object(cc.news, "state", return_value=news), mock.patch.object(cc.news, "cleared_ideas", return_value=([], [])), mock.patch.object(cc.numbers, "videos", side_effect=saved), \
                mock.patch.object(cc.news, "now_et", return_value=dt.datetime(2026, 12, 24, 8, tzinfo=cc.news.ET)):
            d = cc.app.test_client().get("/api/ideas").get_json()
        self.assertEqual((d["ok"], d["day"], [p["story"] for p in d["picks"]], list(d["stories"])), (True, "2026-12-24", ["a"], ["a"]))


class Clearing(unittest.TestCase):
    def setUp(self):
        self.web = cc.app.test_client()
        now = cc.news.now_et().replace(year=2026, month=12, day=24, hour=10)
        self.days = {"2026-12-23": [], "2026-12-24": []}
        for p in (mock.patch.object(cc.news, "now_et", lambda: self.now), mock.patch.object(cc.numbers, "taken", return_value=TODAY), mock.patch.object(cc.numbers, "videos", side_effect=saved)):
            p.start()
            self.addCleanup(p.stop)
        self.now = now
        cc.news.change("2026-12-24", lambda d: d.update(stories=[self.told("n_a", "Good company hands its boss a giant stock award", "GOOD"), self.told("n_b", "Okay company opens a plant in Ohio", "OKAY")], quiet_gone=[]))
        self.addCleanup(lambda: cc.news.change("2026-12-24", lambda d: d.update(stories=[], quiet_gone=[])))

    def told(self, i, headline, *tickers):
        return {"id": i, "headline": headline, "tickers": list(tickers), "rank": 8, "project_id": "", "links": [{"url": f"https://example.com/{i}", "source": "x"}], "updates": [], "batch": "b"}

    def clear(self, **data):
        return self.web.post("/api/ideas/clear", json=data).get_json()

    def shown(self, d):
        return [p["story"] for p in d["picks"]]

    def test_a_cleared_story_is_gone_and_can_be_put_back(self):
        self.assertEqual(self.shown(self.web.get("/api/ideas").get_json()), ["n_a", "n_b"])
        d = self.clear(day="2026-12-24", story="n_a")
        self.assertEqual((self.shown(d), [c["story"] for c in d["cleared"]]), (["n_b"], ["n_a"]))
        self.assertEqual(self.shown(self.web.get("/api/ideas").get_json()), ["n_b"])
        self.assertEqual(len(cc.news.load("2026-12-24")["stories"]), 2, "Market Desk keeps it")
        d = self.clear(day="2026-12-24", story="n_a", gone=False)
        self.assertEqual((self.shown(d), d["cleared"]), (["n_a", "n_b"], []))

    def test_the_same_story_stays_away_the_next_day_but_not_forever(self):
        self.clear(day="2026-12-24", story="n_a")
        self.addCleanup(lambda: cc.news.change("2026-12-25", lambda d: d.update(stories=[])))
        cc.news.change("2026-12-25", lambda d: d.update(stories=[self.told("n_c", "Good company gives its boss a giant stock award", "GOOD"), self.told("n_d", "Good company buys a rival in Texas", "GOOD")]))
        self.now += dt.timedelta(1)
        self.assertEqual(self.shown(self.web.get("/api/ideas").get_json()), ["n_d"], "other news on the same stock still shows")
        self.now += dt.timedelta(6)
        self.assertEqual(self.web.get("/api/ideas").get_json()["cleared"], [])

    def test_other_words_for_the_same_story_are_known(self):
        def s(headline, what="", *tickers):
            return {**self.told("n_x", headline, *(tickers or ("HOOD",))), "what": what, "links": [{"url": f"https://example.com/{hash(headline)}", "source": "x"}]}
        award = s("Robinhood grants CEO Tenev stock award worth up to $17.3B", "A filing shows Robinhood gave Vlad Tenev 20.75 million performance stock units in five steps, running through 2038.")
        self.assertTrue(cc.news.same_idea(award, s("Robinhood board approves huge pay package", "The plan for Vlad Tenev could be worth $17 billion.")))
        self.assertTrue(cc.news.same_idea(award, s("Vlad Tenev's giant payday", "Robinhood gave its CEO 20.75 million performance stock units, running through 2038.")))
        for other in (s("Robinhood CEO wants staff running AI agents around the clock", "Vlad Tenev said on a podcast that he expects every worker to manage a team of AI agents that keeps working while they sleep."),
                      s("Needham trims Robinhood target to $102, keeps Buy rating", "Needham analyst John Todaro lowered his Robinhood price target to $102 from $105."),
                      s("Fund raises $17.3 billion", "", "COIN")):
            self.assertFalse(cc.news.same_idea(award, other), other["headline"])

    def test_a_quiet_stock_can_be_cleared_too(self):
        cc.news.change("2026-12-24", lambda d: d.update(stories=[]))
        cc.news.change("2026-12-24", lambda d: d.update(stories=[self.told("n_z", "Nothing big", "ZZ")]))
        d = self.clear(day="2026-12-24", ticker="GOOD")
        self.assertEqual([q["record"]["ticker"] for q in d["quiet"]], ["OKAY"])
        self.assertEqual([q["record"]["ticker"] for q in self.clear(day="2026-12-24", ticker="GOOD", gone=False)["quiet"]], ["GOOD", "OKAY"])

    def test_wrong_requests_change_nothing(self):
        self.assertEqual(self.web.post("/api/ideas/clear", json={"day": "2026-12-24"}).status_code, 400)
        self.assertEqual(self.web.post("/api/ideas/clear", json={"day": "2026-12-24", "story": "n_none"}).status_code, 404)
        self.assertEqual(self.web.post("/api/ideas/clear", json={"day": "1999-01-01", "ticker": "GOOD"}).status_code, 404)
        self.assertNotIn("1999-01-01", cc.news.days(400))


if __name__ == "__main__":
    unittest.main()
