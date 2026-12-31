"""Cheat sheets: only confirmed lines with a real link, his own changes survive an update, and they renew on time."""

import datetime as dt
import json
import threading
import time
import unittest
from unittest import mock

import cc_news as news
import cc_sheets as sheets
import clipcutter as cc

NOW = dt.datetime(2027, 1, 13, 20, 0, tzinfo=news.ET)  # a Wednesday evening
PAGE = "https://a.com/results"


def link(url=PAGE):
    return {"url": url, "source": "Results", "date": "2026-10-29"}


def answer(word="", **more):
    def lines(part, n):
        return [{"text": f"{part} point {i} says something {word or 'plain'} about item{part}{i}", "links": [link()]} for i in range(n)]
    return {"big": {"text": f"The main point {word}", "links": [link()]}, "period": "July to September 2026", "foot": {"text": "Margin was 31.8%", "links": [link()]},
            "numbers": [{"label": "Total sales", "value": "$10B", "change": "25%", "links": [link()]}, {"label": "Ads", "value": "$2B", "change": "-3.5%", "links": [link()]}],
            "asks": [{"q": f"Why number {i}?", "text": f"Because of reason{i}", "links": [link()]} for i in range(6)], "bull": lines("bull", 5), "bear": lines("bear", 5), "deals": lines("deal", 5), **more}


class Base(unittest.TestCase):
    def setUp(self):
        cc.init_db()
        cc.app.config["TESTING"] = True
        news._table()
        self.clean()
        self.addCleanup(self.clean)
        self.now, self.live, self.first, self.wrong, self.calls = NOW, False, answer(), set(), []
        for where, name, fn in ((news, "now_et", lambda: self.now), (news, "_claude", lambda: "claude"), (news, "search", self.search), (news, "due", lambda now: None), (news, "PLAN_USE", {}),
                                (sheets, "_last_show", lambda: "2027-01-13T16:00:00-05:00"), (sheets.cc_plans, "_fetch", lambda stocks: {}), (sheets, "settings", lambda: {"auto": True})):
            p = mock.patch.object(where, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def clean(self):
        sheets._table()
        sheets.BUSY.clear()
        with cc.with_db() as conn:
            conn.execute("DELETE FROM cheat_sheets")
            conn.execute("DELETE FROM news_desk")
            conn.commit()

    def search(self, prompt, claude, need="stories", model=""):
        self.calls.append((need, prompt))
        if need == "asks":
            if isinstance(self.first, Exception):
                raise self.first
            return self.first, {news.link_key(PAGE)}
        rows = [r for r in prompt.splitlines() if r.startswith("[l_")]
        return {"checks": [{"id": r[1:13], "verdict": "wrong" if any(w in r for w in self.wrong) else "right", "why": ""} for r in rows]}, set()

    def made(self, key="NVDA", days=0, **more):
        sheets.change(key, lambda d: d.update({"made": (self.now - dt.timedelta(days)).isoformat(), **more}))

    def all_made(self, days=0):
        for k in sheets.SHEETS:
            self.made(k, days)


class MakingTests(Base):
    def test_only_what_the_second_look_confirms_is_shown(self):
        self.wrong = {"bull point 0", "Ads: $2B"}
        self.first["numbers"].append({"label": "Cloud", "value": "$1B", "change": "+7%", "links": [link()]})
        self.assertTrue(sheets._go("NVDA"))
        s = sheets.state("NVDA")
        self.assertEqual([x["label"] for x in s["numbers"]], ["Total sales", "Cloud"])
        self.assertNotIn("bull point 0", json.dumps(s["bull"]))
        self.assertEqual([len(s[p]) for p in sheets.PARTS], [5, 4, 4, 4])
        self.assertEqual({x["verdict"] for x in sheets.load("NVDA")["left_out"]} & {"wrong"}, {"wrong"})

    def test_a_line_nobody_checked_stays_off(self):
        draft = sheets.clean(answer(), {news.link_key(PAGE)})
        self.assertEqual(sheets._every(sheets.confirmed(draft, [])), [])
        self.assertEqual(sheets._every(sheets.confirmed(draft, "nonsense")), [])

    def test_the_check_may_say_less_but_never_add_a_number(self):
        draft = sheets.clean(answer(), {news.link_key(PAGE)})
        a, b, c, d = (draft["bull"][i]["id"] for i in range(4))
        out = sheets.confirmed(draft, [{"id": a, "verdict": "loose", "fix": "Bull point 0 only says something in July to September 2026"}, {"id": b, "verdict": "loose", "fix": "It grew 88%"},
                                       {"id": c, "verdict": "cannot", "fix": "Something else"}, {"id": d, "verdict": "loose", "fix": ""}, {"id": draft["numbers"][0]["id"], "verdict": "loose", "fix": "Sales"}])
        self.assertEqual([(x["text"], bool(x["was"])) for x in sheets._every(out)], [("Bull point 0 only says something in July to September 2026", True)])
        self.assertEqual(out["bull"][0]["links"], draft["bull"][0]["links"])
        self.assertEqual(len(out["left_out"]), len(sheets._every(draft)) - 1)

    def test_an_answer_doesnt_repeat_its_question(self):
        draft = sheets.clean(answer(asks=[{"q": "Why?", "text": "Why? Because.", "links": [link()]}]), {news.link_key(PAGE)})
        self.assertEqual(draft["asks"][0]["text"], "Because.")
        out = sheets.confirmed(draft, [{"id": draft["asks"][0]["id"], "verdict": "loose", "fix": "Why? Partly because."}])
        self.assertEqual(out["asks"][0]["text"], "Partly because.")

    def test_a_company_without_its_numbers_isnt_a_sheet(self):
        self.first = answer(numbers=[])
        self.assertFalse(sheets._go("NVDA"))
        self.assertEqual(sheets.state("NVDA")["made"], "")

    def test_a_link_the_search_never_returned_takes_the_line_with_it(self):
        self.first = answer(bull=[{"text": "Made-up link", "links": [link("https://nowhere.com/x")]}])
        self.assertTrue(sheets._go("NVDA"))
        self.assertEqual(sheets.state("NVDA")["bull"], [])

    def test_a_line_that_would_be_cut_off_is_left_out(self):
        self.assertIsNone(sheets.clean(answer(big={"text": "word " * 90, "links": [link()]}), {news.link_key(PAGE)})["big"])

    def test_changes_are_tidy_percentages(self):
        self.assertEqual([sheets._percent(x) for x in ("25%", "+1,020%", "-3.5%", "\u22124%", "up a lot", "")], ["+25%", "+1,020%", "-3.5%", "-4%", "", ""])

    def test_when_an_update_fails_the_old_sheet_stays(self):
        sheets._go("NVDA")
        before = sheets.state("NVDA")
        for broken in (news.Away("no"), answer(asks=[], bull=[], bear=[], deals=[]), RuntimeError("boom")):
            self.first = broken
            with mock.patch.object(sheets.log, "exception"):
                self.assertFalse(sheets._go("NVDA"))
            after = sheets.state("NVDA")
            self.assertEqual((after["made"], after["bull"]), (before["made"], before["bull"]))
            self.assertTrue(after["problem"])
        self.first = answer()
        self.assertTrue(sheets._go("NVDA"))
        self.assertEqual(sheets.state("NVDA")["problem"], "")

    def test_only_later_changes_are_new(self):
        sheets._go("NVDA")
        self.assertFalse(any(x["new"] for x in sheets.state("NVDA")["bull"]))
        self.first["bull"][0] = {"text": "A completely fresh argument", "links": [{**link(), "date": "2027-01-13"}]}
        self.first["bear"][0] = {"text": "Some older worry nobody mentioned before", "links": [link()]}  # from October
        self.now += dt.timedelta(hours=2)
        sheets._go("NVDA")
        self.assertEqual([x["text"] for x in sheets.state("NVDA")["bull"] if x["new"]], ["A completely fresh argument"])
        self.assertFalse(any(x["new"] for x in sheets.state("NVDA")["bear"]))
        self.first["bull"][1] = {"text": "About itembull1 it says something plain as bull point 1", "links": [link()]}  # other words
        self.first["numbers"][0]["value"] = "$12B"
        self.now += dt.timedelta(hours=2)
        sheets._go("NVDA")
        s = sheets.state("NVDA")
        self.assertEqual([x["new"] for x in s["bull"]], [True, False, False, False])
        self.assertEqual([x["new"] for x in s["numbers"]], [True, False])

    def test_the_second_search_sees_the_period_and_the_links(self):
        sheets._go("BMNR")
        need, prompt = self.calls[1]
        self.assertEqual(need, "checks")
        self.assertIn("Total sales: $10B, +25% (July to September 2026) Links: " + PAGE, prompt)
        self.assertIn("ether", self.calls[0][1])


class HisChangesTests(Base):
    def test_a_removed_line_stays_away_after_an_update(self):
        sheets._go("NVDA")
        line = sheets.state("NVDA")["bull"][0]
        sheets.remove_line("NVDA", line["id"])
        self.first["bull"][0]["text"] += " now"  # nearly the same words
        sheets._go("NVDA")
        s = sheets.state("NVDA")
        self.assertNotIn("itembull0", json.dumps(s["bull"]))
        self.assertEqual(s["gone"], 1)
        sheets.put_back("NVDA", line["id"])
        self.assertIn("itembull0", json.dumps(sheets.state("NVDA")["bull"]))

    def test_a_removed_number_stays_away_next_quarter(self):
        sheets._go("NVDA")
        sheets.remove_line("NVDA", sheets.state("NVDA")["numbers"][1]["id"])
        self.first["numbers"][1]["value"] = "$2.4B"
        sheets._go("NVDA")
        self.assertEqual([x["label"] for x in sheets.state("NVDA")["numbers"]], ["Total sales"])

    def test_his_own_lines_survive_and_can_be_undone(self):
        sheets.add_line("NVDA", "I bought at 100")
        sheets._go("NVDA")
        own = sheets.state("NVDA")["own"]
        self.assertEqual([x["text"] for x in own], ["I bought at 100"])
        sheets.remove_line("NVDA", own[0]["id"])
        self.assertEqual(sheets.state("NVDA")["own"], [])
        sheets.put_back("NVDA", own=own[0])
        self.assertEqual(sheets.state("NVDA")["own"], own)

    def test_the_routes(self):
        c = cc.app.test_client()
        self.assertEqual(len(c.get("/api/sheets").get_json()["sheets"]), 29)
        self.assertEqual(c.get("/api/sheets/COIN").status_code, 404)
        self.assertEqual(c.post("/api/sheets/NVDA/lines", json={"text": " "}).status_code, 400)
        own = c.post("/api/sheets/NVDA/lines", json={"text": "Mine"}).get_json()["own"]
        self.assertEqual(c.delete(f"/api/sheets/NVDA/lines/{own[0]['id']}").get_json()["own"], [])
        self.assertEqual(c.delete("/api/sheets/NVDA/lines/l_none").status_code, 400)
        with mock.patch.object(sheets, "price", side_effect=OSError("away")):
            self.assertEqual(c.get("/api/sheets/NVDA/price").get_json(), {"ok": False, "rows": []})


class NewsTests(Base):
    def story(self, day, headline, tickers, rank=7, time_="09:00", **more):
        s = {"id": "s" + str(abs(hash(headline)))[:8], "headline": headline, "tickers": tickers, "rank": rank, "time": f"{day}T{time_}:00-05:00", "what": "What", "updates": [], "links": [{"url": "https://n.com/" + headline.replace(" ", "-"), "source": "News"}], **more}
        news.change(day, lambda d: d.setdefault("stories", []).append(s))

    def test_the_latest_news_comes_from_the_lists(self):
        self.story("2027-01-12", "Nvidia signs a chip deal", ["NVDA"])
        self.story("2027-01-13", "Nvidia signs a big chip deal", ["NVDA"])   # the same thing again
        self.story("2027-01-13", "Something about Ford", ["F"], 9)
        self.story("2027-01-13", "Suppliers rise", ["A", "B", "NVDA"], 9)    # only in passing
        self.story("2027-01-13", "Nvidia hires a boss", ["NVDA"], time_="18:00")
        self.story("2026-12-20", "Nvidia news from last year", ["NVDA"], 10)
        got = sheets.state("NVDA")["news"]
        self.assertEqual([(x["text"], x["new"]) for x in got], [("Nvidia hires a boss", True), ("Nvidia signs a big chip deal", False)])

    def test_topics_go_by_the_words(self):
        self.story("2027-01-13", "Senate votes on AI safety law", ["GOOGL"])
        self.story("2027-01-13", "Ether climbs again", [])
        self.assertEqual(len(sheets.state("AIRULES")["news"]), 1)
        self.assertEqual(len(sheets.state("BMNR")["news"]), 1)
        self.assertEqual(sheets.state("CYBER")["news"], [])


class WhenTests(Base):
    def why(self, key="NVDA", dates=None):
        return sheets.reason(key, sheets.load(key), self.now, dates or {})

    def test_reasons(self):
        self.assertEqual(self.why(), "first")
        self.made(days=20)
        self.assertEqual(self.why(), "")
        self.made(days=31)
        self.assertEqual(self.why(), "age")
        self.made("FED", 8)
        self.assertEqual(self.why("FED"), "age")

    def test_new_results_the_same_evening(self):
        self.made(days=2)
        today = {"NVDA": {"date": "2027-01-13", "sure": True, "when": "after"}}
        self.assertEqual(self.why(dates=today), "earnings")
        self.now = NOW.replace(hour=17)
        self.assertEqual(self.why(dates=today), "")
        moved = {"NVDA": {"date": "2027-04-20", "sure": False, "when": "", "past": "2027-01-13", "past_when": "before"}}
        self.assertEqual(self.why(dates=moved), "earnings")
        guess = {"NVDA": {"date": "2027-01-13", "sure": False, "when": ""}}
        self.now = NOW
        self.assertEqual(self.why(dates=guess), "")

    def test_bitmine_on_mondays(self):
        self.now = dt.datetime(2027, 1, 11, 10, 0, tzinfo=news.ET)
        self.made("BMNR", 2)
        self.assertEqual(self.why("BMNR"), "monday")
        self.made("BMNR", 0)
        self.assertEqual(self.why("BMNR"), "")

    def test_big_news_renews_a_sheet_that_is_a_week_old(self):
        NewsTests.story(self, "2027-01-13", "Nvidia buys a country", ["NVDA"], 10)
        self.made(days=2)
        self.assertEqual(self.why(), "")
        self.made(days=8)
        self.assertEqual(self.why(), "news")

    def test_one_at_a_time_and_nothing_new_while_live(self):
        self.assertEqual(sheets.due(self.now, False), "NVDA")
        self.assertEqual(sheets.due(self.now, True), "")
        sheets.BUSY["MU"] = "looking"
        self.assertEqual(sheets.due(self.now, False), "")

    def test_results_come_before_everything_even_while_live(self):
        with mock.patch.object(sheets, "_dates", lambda now: {"SOFI": {"date": "2027-01-13", "sure": True, "when": "after"}}):
            self.made("SOFI", 3)
            self.assertEqual(sheets.due(self.now, True), "SOFI")

    def test_the_plan_keeps_room_for_the_news(self):
        again = self.now.timestamp() + 3600
        sheets.change("_use", lambda d: d.update(seven_day={"used": .66, "again": again}))
        self.assertEqual(sheets.due(self.now, False), "")
        self.assertTrue(sheets.index()["waits"])
        self.made("BMNR", 9)
        self.assertEqual(sheets.due(self.now, False), "BMNR")  # Monday's numbers still come
        self.now += dt.timedelta(hours=2)  # the limit started again
        self.assertEqual(sheets.due(self.now, False), "BMNR")
        self.assertEqual(sheets.index()["waits"], "")

    def test_it_doesnt_try_all_night(self):
        self.all_made()
        self.first = news.Away("no")
        sheets.change("MU", lambda d: d.update(made=""))
        for hours, want in ((0, "MU"), (.5, ""), (1, "MU"), (1.1, "MU"), (5, ""), (25, "MU")):
            got = sheets.due(self.now + dt.timedelta(hours=0), False)
            self.assertEqual(got, want, hours)
            if got:
                sheets._go("MU")
            self.now += dt.timedelta(hours={0: .5, .5: .6, 1: 1.1, 1.1: 5, 5: 20}.get(hours, 0))

    def test_switched_off(self):
        with mock.patch.object(sheets, "settings", lambda: {"auto": False}):
            self.assertEqual(sheets.due(self.now, False), "")

    def test_a_click_makes_it_now(self):
        go = threading.Event()
        with mock.patch.object(news, "_claude", lambda: go.wait(5) and "claude"):
            self.assertEqual(cc.app.test_client().post("/api/sheets/NVDA/update").get_json()["busy"], "looking")
            go.set()
            self.finish()

    def finish(self):
        for _ in range(300):
            if not sheets.BUSY:
                break
            time.sleep(.01)
        self.assertTrue(sheets.state("NVDA")["made"])


class PriceTests(unittest.TestCase):
    def test_price(self):
        q = {"symbol": "GOOGL", "code": 0, "last": "279.80", "change_pct": "-0.4%", "yrhiprice": "350.00", "mktcapView": "3.384T", "curmktstatus": "PRE_MKT", "ExtendedMktQuote": {"last": "281", "change_pct": "0.43%"}}
        coin = {"symbol": "ETH.CM=", "code": 0, "last": "3,000", "change_pct": "1%", "curmktstatus": "REG_MKT"}
        got = sheets.read_price({"FormattedQuoteResult": {"FormattedQuote": [q, coin, {"symbol": "X", "code": 1}]}})
        self.assertEqual([(x["symbol"], x["price"], x["off_high"], x["worth"]) for x in got], [("GOOGL", 279.8, -20, "3.384T"), ("ETH", 3000.0, None, "")])
        self.assertEqual(got[0]["after"], {"when": "premarket", "price": 281.0, "pct": .43})
        self.assertEqual(sheets.read_price({}), [])


if __name__ == "__main__":
    unittest.main()
