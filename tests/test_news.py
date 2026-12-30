"""Market Desk's news list: it only grows, keeps no made-up links, and is ready before the shows."""

import datetime as dt
import json
import threading
import time
import unittest
from unittest import mock

import cc_news as news
import clipcutter as cc

TIDY = news.tidy  # the real one; the other tests go without it
DAY = "2026-12-22"
NOW = dt.datetime(2026, 12, 22, 7, 0, tzinfo=news.ET)
SINCE = dt.datetime(2026, 12, 21, 16, 0, tzinfo=news.ET)


def raw(url="https://a.com/one", headline="Micron doubles its Idaho plant budget", **more):
    return {"tickers": ["MU"], "sector": "chips", "headline": headline, "tone": "good", "status": "confirmed", "time": "2026-12-22 06:10", "source": "Reuters",
            "url": url, "what": "Micron will spend more.", "numbers": [{"label": "Budget", "value": "$50B"}], "why": "More supply.", "unknown": "", "ask": "Is it enough?", "rank": 7, **more}


def keys(*urls):
    return {news.link_key(u) for u in urls}


class Base(unittest.TestCase):
    def setUp(self):
        cc.init_db()
        news._table()
        self.clean()
        self.addCleanup(self.clean)
        self.now = NOW
        for name, fn in (("now_et", lambda: self.now), ("prices", mock.Mock(return_value={"at": 1.0, "market": [], "stocks": [{"symbol": "NVDA", "price": 100, "pct": 1}]})),
                         ("_claude", lambda: "claude"), ("search", self.search), ("tidy", lambda *a: None)):
            p = mock.patch.object(news, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.asked = []
        self.answers = {}

    def clean(self):
        with cc.with_db() as conn:
            conn.execute("DELETE FROM news_desk")
            conn.commit()

    def search(self, prompt, claude):
        if prompt.startswith("A host"):
            return {"stories": []}, set()
        topic = next(k for k, _, t in news.TOPICS if t in prompt)
        self.asked.append((topic, prompt))
        answer = self.answers.get(topic, {"stories": []})
        if isinstance(answer, Exception):
            raise answer
        return answer, keys(*(x["url"] for k in ("stories", "updates") for x in answer.get(k, [])))

    def run_now(self, batch="", topics=None):
        news.start(batch, topics)
        for _ in range(400):
            if not news.RUN:
                return news.load(DAY)
            time.sleep(0.01)
        self.fail("the run never ended")


class ListTests(Base):
    def test_a_second_run_only_adds(self):
        self.answers = {"chips": {"stories": [raw()]}}
        first = self.run_now("morning")
        story = first["stories"][0]
        self.now = NOW.replace(hour=14)
        self.answers = {"chips": {"stories": [raw(headline="Micron budget rewritten by a later search")],
                                  "updates": [{"id": story["id"], "text": "Shares rose 4%.", "time": "2026-12-22 13:05", "source": "CNBC", "url": "https://b.com/two", "status": "reported", "rank": 9}]},
                        "space": {"stories": [raw("https://c.com/three", "Rocket Lab wins a launch deal", tickers=["RKLB"], sector="space")]}}
        second = self.run_now("afternoon")
        self.assertEqual([s["headline"] for s in second["stories"]], [story["headline"], "Rocket Lab wins a launch deal"])
        kept = second["stories"][0]
        self.assertEqual({k: kept[k] for k in ("what", "why", "headline", "time", "links", "batch")}, {k: story[k] for k in ("what", "why", "headline", "time", "links", "batch")})
        self.assertEqual([u["text"] for u in kept["updates"]], ["Shares rose 4%."])
        self.assertEqual(second["batches"][1]["new"], 2)

    def test_the_second_search_knows_the_list_and_looks_back_only_to_the_last_one(self):
        self.answers = {"chips": {"stories": [raw()]}}
        sid = self.run_now("morning")["stories"][0]["id"]
        self.assertIn("December 21, 2026, 4:00 PM", self.asked[0][1])
        self.asked.clear()
        self.now = NOW.replace(hour=14)
        self.run_now("afternoon")
        for _, prompt in self.asked:
            self.assertIn(f"[{sid}] MU: Micron doubles", prompt)
            self.assertIn("December 22, 2026, 6:15 AM", prompt)

    def test_every_search_knows_all_of_the_last_days(self):
        def day(d, n, name):
            def fill(x):
                x["stories"] = [dict(news.clean_story(raw(f"https://a.com/{d}/{i}", f"{name} number {i}"), "chips", "m", SINCE, NOW, keys(f"https://a.com/{d}/{i}"))) for i in range(n)]
            news.change(d, fill)
        day("2026-12-21", 81, "Monday"), day("2026-12-20", 2, "Sunday"), day("2026-12-18", 2, "Friday")
        self.answers = {"chips": {"stories": [raw()]}}
        self.run_now("morning")
        self.now = NOW.replace(hour=14)
        self.run_now("afternoon")
        self.assertEqual(len(self.asked), 2 * len(news.TOPICS))
        for _, prompt in self.asked:
            for text in ("Monday number 0\n", "Monday number 80\n", "Sunday number 1\n"):
                self.assertIn(text, prompt)
            self.assertNotIn("Friday number", prompt)

    def test_a_repeat_from_an_earlier_day_is_marked_and_stays(self):
        self.answers = {"chips": {"stories": [raw(), raw("https://b.com/2", "Nvidia buys a startup", tickers=["NVDA"])]}}
        a, b = [s["id"] for s in self.run_now("morning")["stories"]]
        before = [("2026-12-21", {"id": "n_old", "headline": "Micron to double its budget", "tickers": ["MU"], "what": "", "updates": []})]
        answer = {"same": [], "again": [{"today": a, "earlier": "n_old", "new": ""}, {"today": b, "earlier": "n_old", "new": "It has closed."}, {"today": b, "earlier": "n_old"},
                                         {"today": b, "earlier": "n_none", "new": ""}, {"today": "n_none", "earlier": "n_old", "new": ""}, "x", [a], {"today": ["y"]}]}
        with mock.patch.object(news, "tidy", TIDY), mock.patch.object(news, "earlier", return_value=before), mock.patch.object(news.live, "plan_json", return_value=(answer, "m")) as ask:
            news.tidy(DAY, "morning")
            self.assertIn(f"NEW [{a}]", ask.call_args[0][0])
            self.assertIn("[n_old] MU: Micron to double", ask.call_args[0][0])
        got = news.load(DAY)["stories"]
        self.assertEqual([s.get("again") for s in got], [{"day": "2026-12-21", "headline": "Micron to double its budget"}, None])

    def test_two_write_ups_are_only_a_repeat_when_both_are(self):
        def two(*again):
            data = {"stories": [dict(news.clean_story(raw(f"https://a.com/{i}", f"Story number {i} here"), "chips", "m", SINCE, NOW, keys(f"https://a.com/{i}")), id=f"n_{i}") for i in (1, 2)]}
            before = [("2026-12-21", {"id": "n_old", "headline": "h"})]
            news.mark_again(data, [{"today": i, "earlier": "n_old", "new": ""} for i in again], "m", before)
            news.join_same(data, [["n_1", "n_2"]], "m")
            return [bool(s.get("again")) for s in data["stories"]]
        self.assertEqual([two("n_1", "n_2"), two("n_1"), two("n_2"), two()], [[True], [False], [False], [False]])

    def test_the_last_run_before_a_day_skips_what_failed(self):
        def runs(*b):
            return lambda d: d.update(batches=[{"id": str(i), "started": f"t{i}", "finished": "x", **x} for i, x in enumerate(b)])
        self.assertEqual(news.last_run_before(DAY), "")
        news.change("2026-12-18", runs({}, {}))
        news.change("2026-12-21", runs({"problem": "Away"}, {"slept": True}, {"finished": ""}))
        self.assertEqual(news.state(DAY)["last_before"], "t1")

    def test_the_same_update_isnt_added_twice(self):
        self.answers = {"chips": {"stories": [raw()]}}
        sid = self.run_now("morning")["stories"][0]["id"]
        up = {"id": sid, "text": "Shares rose.", "time": "", "source": "CNBC", "url": "https://b.com/two?utm_source=x"}
        self.now = NOW.replace(hour=14)
        self.answers = {"chips": {"stories": [], "updates": [up]}, "core": {"stories": [], "updates": [{**up, "url": "https://b.com/two"}]}}
        self.assertEqual(len(self.run_now("afternoon")["stories"][0]["updates"]), 1)

    def test_a_link_the_search_never_saw_is_dropped(self):
        data = news.load(DAY)
        added = news.add_answer(data, {"stories": [raw("https://made.up/story"), raw("https://a.com/"), raw("javascript:alert(1)"), raw("https://a.com/real")]},
                                "chips", "b", SINCE, NOW, keys("https://a.com/", "https://a.com/real"))
        self.assertEqual((added, data["stories"][0]["links"][0]["url"]), (1, "https://a.com/real"))

    def test_a_wrong_x_link_is_dropped_and_the_story_stays(self):
        seen = keys("https://a.com/one", "https://x.com/someone/status/12", "https://x.com/someone")
        got = [news.clean_story(raw(x_url=u), "chips", "b", SINCE, NOW, seen)["links"][1:] for u in ("https://x.com/someone/status/12", "https://x.com/someone", "https://x.com/a/status/9")]
        self.assertEqual([len(x) for x in got], [1, 0, 0])

    def test_old_news_and_times_in_the_future(self):
        seen = keys("https://a.com/one")
        self.assertIsNone(news.clean_story(raw(time="2026-12-19 09:00"), "chips", "b", SINCE, NOW, seen))
        self.assertEqual(news.clean_story(raw(time="2026-12-22 23:00"), "chips", "b", SINCE, NOW, seen)["time"], "")
        self.assertEqual(news.clean_story(raw(time="about noon"), "chips", "b", SINCE, NOW, seen)["time"], "")

    def test_padding_is_left_out(self):
        self.assertIsNone(news.clean_story(raw(rank=2), "chips", "b", SINCE, NOW, keys("https://a.com/one")))

    def test_nonsense_answers_dont_break_the_list(self):
        data = news.load(DAY)
        bad = {"stories": [None, "x", {"url": 5}, raw(numbers="x", rank="high", tickers="MU", table={"columns": ["a"]}, tone="great", status=3, sector="?")],
               "updates": [None, {"id": "n_none"}], "releases": [3, {"name": "x"}], "coming": ["x", {"date": "soon", "what": "x"}]}
        for topic in ("markets", "chips"):
            news.add_answer(data, bad, topic, "b", SINCE, NOW, keys("https://a.com/one"))
        self.assertEqual([(s["rank"], s["tone"], s["status"], s["tickers"], s["numbers"], s["table"]) for s in data["stories"]], [(5, "mixed", "reported", [], [], None)])

    def test_the_same_story_from_two_searches_is_one(self):
        self.answers = {"chips": {"stories": [raw()]}, "core": {"stories": [raw("https://b.com/x", "Micron doubles Idaho plant budget to $50B")]}}
        got = self.run_now("morning")["stories"]
        self.assertEqual((len(got), len(got[0]["links"])), (1, 2))
        a = news.clean_story(raw(headline="Nvidia raises buyback by $50B", tickers=["NVDA"]), "chips", "b", SINCE, NOW, keys("https://a.com/one"))
        b = news.clean_story(raw("https://b.com/x", "Nvidia faces new export probe", tickers=["NVDA"]), "chips", "b", SINCE, NOW, keys("https://b.com/x"))
        self.assertFalse(news.same_story(a, b))

    def test_joining_repeats_never_removes_what_was_there_before(self):
        data = {"stories": [dict(news.clean_story(raw(f"https://a.com/{i}", f"Story number {i} here"), "chips", b, SINCE, NOW, keys(f"https://a.com/{i}")), id=f"n_{i}", time=t)
                            for i, b, t in ((1, "morning", "2026-12-22T06:00"), (2, "morning", "2026-12-22T06:00"), (3, "afternoon", "2026-12-22T13:00"), (4, "afternoon", "2026-12-22T05:00"))]}
        news.join_same(data, [["n_1", "n_2", "n_3"], ["n_2", "n_4"], "x", ["n_9"]], "afternoon")
        self.assertEqual([s["id"] for s in data["stories"]], ["n_1", "n_2"])
        self.assertEqual([len(s["updates"]) for s in data["stories"]], [1, 0])
        self.assertEqual(len(data["stories"][1]["links"]), 2)

    def test_releases_fill_in_and_never_early(self):
        data = news.load(DAY)
        rel = lambda actual, at="2026-12-22 08:30": {"stories": [], "releases": [{"name": "November PCE inflation", "time": at, "rows": [{"label": "Core PCE, yearly", "expected": "3.4%", "actual": actual}]}]}
        news.add_answer(data, rel("3.5%"), "markets", "a", SINCE, NOW, set())
        self.assertEqual(data["releases"][0]["rows"][0], {"label": "Core PCE, yearly", "expected": "3.4%", "actual": ""})
        news.add_answer(data, rel("3.4%"), "markets", "b", SINCE, NOW.replace(hour=9), set())
        self.assertEqual((len(data["releases"]), data["releases"][0]["rows"][0]["actual"]), (1, "3.4%"))


    def test_dates_keep_their_time_and_go_by_the_clock(self):
        data = news.load(DAY)
        news.add_answer(data, {"stories": [], "coming": [
            {"date": DAY, "time": "16:05", "what": "Nike earnings"}, {"date": DAY, "time": "soon", "what": "Court ruling on tariffs"},
            {"date": DAY, "time": "9:45", "what": "Fed governor speaks"}]}, "markets", "a", SINCE, NOW, set())
        self.assertEqual([c["time"] for c in data["coming"]], ["09:45", "16:05", ""])
        self.assertIn("9:45 AM", news.page(data))


    def test_a_spoiled_answer_keeps_the_stories_that_can_be_read(self):
        two = [json.dumps(raw(more=BreakdownTests.MORE)), json.dumps(raw("https://a.com/two", "Broadcom signs a deal"))]
        got = news.salvage('Here: {"stories":[' + two[0] + ',{"tickers":["X"],"headline":"He said "no" today"},' + two[1] + '],"updates":[]}')
        self.assertEqual(([s["headline"] for s in got["stories"]], got["partial"]), ([raw()["headline"], "Broadcom signs a deal"], True))
        self.assertEqual(news.salvage('{"stories":[{"headline":"line\nbreak"}]}'), {"stories": [{"headline": "line\nbreak"}]})
        self.assertEqual((news.salvage("Sorry."), news.salvage("{")), ({}, {}))


class BreakdownTests(Base):
    MORE = {"background": "Micron makes memory.", "analysis": "More plants, more supply.", "good": "", "bad": "Prices could fall.", "watch": "January."}

    def test_a_story_comes_with_its_breakdown_and_the_card_has_it(self):
        s = news.clean_story(raw(more=self.MORE), "chips", "b", SINCE, NOW, keys("https://a.com/one"))
        self.assertEqual(s["more"], self.MORE)
        self.assertIn("In depth: More plants, more supply.", news.card_text(s, DAY))
        for bad in (None, "x", {}, {"good": "x"}, {"analysis": 4 and ""}):
            self.assertEqual(news.clean_more(bad), {})

    def test_missing_breakdowns_are_written_after_the_run_and_never_twice(self):
        self.answers = {"chips": {"stories": [raw(), raw("https://a.com/two", "Broadcom signs a networking deal", tickers=["AVGO"], more=self.MORE)]}}
        calls = []

        def search(prompt, claude):
            if not prompt.startswith("A host"):
                return self.search(prompt, claude)
            calls.append(prompt)
            return {"stories": [{"id": s["id"], "more": {**self.MORE, "background": "Later."}} for s in news.load(DAY)["stories"]]}, set()
        with mock.patch.object(news, "search", search):
            got = self.run_now("morning")["stories"]
            self.assertEqual([s["more"]["background"] for s in got], ["Later.", "Micron makes memory."])
            self.assertEqual((len(calls), "Broadcom" in calls[0]), (1, False))
            self.assertEqual(news.explain(DAY, [s["id"] for s in got]), 0)
        self.assertEqual((len(calls), news.EXPLAINING), (1, set()))

    def test_when_the_plan_is_away_the_story_stays_as_it_is(self):
        self.answers = {"chips": {"stories": [raw(rank=4)]}}
        sid = self.run_now("morning")["stories"][0]["id"]
        cc.app.config["TESTING"] = True
        http = cc.app.test_client()
        with mock.patch.object(news, "search", side_effect=news.Away("limit")):
            self.assertEqual(http.post(f"/api/news/{DAY}/stories/{sid}/explain").status_code, 503)
        self.assertEqual((news.load(DAY)["stories"][0]["more"], news.EXPLAINING), ({}, set()))
        self.assertEqual(http.post(f"/api/news/{DAY}/stories/n_gone/explain").status_code, 404)


class RunTests(Base):
    def test_one_failed_topic_keeps_the_rest(self):
        self.answers = {"chips": {"stories": [raw()]}, "ai": news.Away("limit")}
        got = self.run_now("morning")
        self.assertEqual((len(got["stories"]), got["batches"][0]["failed"], got["batches"][0]["problem"]), (1, ["ai"], ""))
        self.assertNotIn("ai", got["checked"])

    def test_when_the_plan_is_away_it_says_so_and_changes_nothing(self):
        self.answers = {"chips": {"stories": [raw()]}}
        before = self.run_now("morning")["stories"]
        self.answers = {k: news.Away("limit") for k, _, _ in news.TOPICS}
        got = self.run_now("afternoon")
        self.assertEqual(got["stories"], before)
        self.assertEqual(got["batches"][1]["problem"], news.PLAN_AWAY)

    def test_a_second_click_joins_the_run(self):
        gate = threading.Event()
        with mock.patch.object(news, "search", lambda p, c: (gate.wait(5), ({"stories": []}, set()))[1]):
            a, b = news.start("morning"), news.start()
            gate.set()
            for _ in range(400):
                if not news.RUN:
                    break
                time.sleep(0.01)
        self.assertEqual(a["batch"], b["batch"])
        self.assertEqual(len(news.load(DAY)["batches"]), 1)

    def test_never_a_paid_key(self):
        done = mock.Mock(**{"communicate.return_value": (json.dumps({"type": "result", "result": '{"stories":[]}'}), ""), "poll.return_value": 0})
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t"}), mock.patch.object(news, "_stay_awake"), mock.patch.object(news.subprocess, "Popen", return_value=done) as ran:
            self.real_search("p", "/bin/claude")
        self.assertFalse({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"} & set(ran.call_args.kwargs["env"]))

    real_search = staticmethod(news.search)

    def test_reading_the_answer(self):
        out = "\n".join(map(json.dumps, [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "WebFetch", "input": {"url": "https://a.com/fetched"}}, {"type": "tool_use", "id": "t2", "name": "WebFetch", "input": {"url": "https://a.com/broken"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "fine"}, {"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "no"},
                                                     {"type": "tool_result", "tool_use_id": "t3", "content": 'Links: [{"title":"x","url":"https://b.com/found?a=1"}]'}]}},
            {"type": "result", "result": 'Here: {"stories": []}'}]))
        answer, seen = news.read_stream("noise\n" + out)
        self.assertEqual((answer, seen), ({"stories": []}, {"a.com/fetched", "b.com/found?a=1"}))
        for bad in ("", json.dumps({"type": "result", "is_error": True, "result": "limit"}), json.dumps({"type": "result", "result": "sorry"})):
            self.assertRaises(news.Away, news.read_stream, bad)


    def test_an_odd_answer_never_stops_the_run(self):
        odd = [raw(numbers={"a": 1}), raw(sector=["chips"]), raw(tone=["good"]), raw(status={}), raw(url="https://[bad/x"), raw(rank="inf"), raw(tickers="MU"), "text", None]
        for story in odd:
            news.add_answer(news.load(DAY), {"stories": [story]}, "chips", "b", SINCE, NOW, keys("https://a.com/one"))
        for answer in ({"stories": {"a": 1}}, {"updates": {"id": "x"}}, {"updates": [{"id": ["n_1"]}]}, {"releases": [{"name": "PCE inflation", "rows": {"a": 1}}]}, {"coming": "x"}):
            self.assertEqual(news.add_answer(news.load(DAY), answer, "markets", "b", SINCE, NOW, set()), 0)
        self.answers = {"chips": {"stories": [raw()]}, "ai": KeyError("odd")}
        got = self.run_now("morning")
        self.assertEqual((len(got["stories"]), got["batches"][0]["failed"], got["batches"][0]["problem"]), (1, ["ai"], ""))

    def test_a_run_that_cannot_be_saved_still_ends(self):
        change = news.change
        with mock.patch.object(news, "change", lambda day, fn: (_ for _ in ()).throw(OSError("disk")) if fn.__name__ == "end" else change(day, fn)):
            self.run_now("morning")
        self.assertEqual(news.RUN, {})


class SleepTests(Base):
    real_search = staticmethod(news.search)

    def test_a_run_the_mac_slept_through_ends_and_the_rest_starts_again(self):
        self.answers = {"chips": {"stories": [raw()]}}
        slept, waiting = [0.0], threading.Event()

        def search(prompt, claude):
            if "Neoclouds" in prompt:  # still being asked when the lid closes
                waiting.wait(5)
                raise news.Away("The Mac went to sleep during the search.")
            return self.search(prompt, claude)
        with mock.patch.object(news, "search", search), mock.patch.object(news, "asleep_sec", lambda: slept[0]), mock.patch.object(news, "fill_in") as more:
            news.start("morning")
            for _ in range(300):
                if len(news.load(DAY)["checked"]) == len(news.TOPICS) - 1:
                    break
                time.sleep(0.01)
            slept[0] = 30.0
            self.assertFalse(news.stop_if_slept())  # a short nap is fine
            slept[0] = 900.0
            self.assertTrue(news.stop_if_slept())
            waiting.set()
            for _ in range(400):
                if not news.RUN:
                    break
                time.sleep(0.01)
        d = news.load(DAY)
        self.assertEqual((d["batches"][0]["failed"], d["batches"][0]["problem"], d["batches"][0]["tries"], len(d["stories"])), (["infra"], "", 0, 1))
        more.assert_not_called()
        self.assertEqual(news.due(NOW + dt.timedelta(seconds=20)), ("morning", ["infra"]))  # at once, not after five minutes
        self.run_now("morning", ["infra"])
        self.assertIsNone(news.due(NOW + dt.timedelta(minutes=30)))

    def test_the_search_itself_is_ended(self):
        real = news.subprocess.Popen

        def popen(cmd, **kw):
            return real(["sleep", "30"], **kw)
        out = []

        def ask():
            try:
                self.real_search("p", "/bin/claude")
            except news.Away as e:
                out.append(str(e))
        with mock.patch.object(news, "_stay_awake"), mock.patch.object(news.subprocess, "Popen", popen), mock.patch.dict(news.RUN, {"day": DAY, "asleep": 0.0}), mock.patch.object(news, "asleep_sec", lambda: 500.0):
            t = threading.Thread(target=ask)
            t.start()
            for _ in range(200):
                if news._SEARCHES:
                    break
                time.sleep(0.01)
            news.stop_if_slept()
            t.join(5)
        self.assertEqual((out, news._SEARCHES), (["The Mac went to sleep during the search."], set()))

    def test_only_a_real_wake_up_counts(self):
        for said, awake in (("Current System Capabilities are: CPU Graphics Audio Network \nCurrent Power State: 4", True), ("Current System Capabilities are: CPU Network \n", False), ("", True)):
            with mock.patch.object(news.subprocess, "run", return_value=mock.Mock(stdout=said)):
                self.assertEqual(news.really_awake(), awake)
        with mock.patch.object(news.subprocess, "run", side_effect=OSError):
            self.assertTrue(news.really_awake())

    def test_nothing_starts_while_the_lid_is_closed(self):
        for awake, starts in ((False, 0), (True, 1)):
            ticks = iter([None, None])
            thread = mock.Mock()
            with mock.patch.object(news, "_started", False), mock.patch.object(news.threading, "Thread", thread), mock.patch.object(news, "really_awake", return_value=awake), mock.patch.object(news, "start") as began:
                news.begin_loop(lambda _s: next(ticks))
                with self.assertRaises((StopIteration, RuntimeError)):
                    thread.call_args.kwargs["target"]()
                self.assertEqual(began.call_count > 0, bool(starts))


class ScheduleTests(Base):
    def at(self, h, m=0, day=22):
        return dt.datetime(2026, 12, day, h, m, tzinfo=news.ET)

    def test_when_it_runs(self):
        self.assertIsNone(news.due(self.at(6, 30)))
        self.assertEqual(news.due(self.at(6, 40)), ("morning", None))
        self.assertEqual(news.due(self.at(7, 18)), ("morning", None))  # the Mac was asleep
        self.assertIsNone(news.due(self.at(12, 30)))
        self.assertEqual(news.due(self.at(13, 45)), ("afternoon", None))
        self.assertIsNone(news.due(self.at(17, 30)))
        self.assertIsNone(news.due(self.at(7, 0, 26)))  # Saturday
        self.assertIsNone(news.due(self.at(7, 0, 25)))  # Christmas

    def test_it_runs_once_and_retries_only_what_failed(self):
        self.answers = {"ai": news.Away("limit")}
        self.run_now("morning")
        self.assertIsNone(news.due(news.now_et() + dt.timedelta(minutes=2)))
        self.assertEqual(news.due(news.now_et() + dt.timedelta(minutes=6)), ("morning", ["ai"]))
        self.now = NOW + dt.timedelta(minutes=6)
        self.answers = {}
        self.run_now("morning", ["ai"])
        self.assertIsNone(news.due(self.at(8)))

    def test_reopening_the_app_never_builds_the_list_again(self):
        self.answers = {"chips": {"stories": [raw()]}}
        before = self.run_now("morning")
        self.asked.clear()
        for minutes in (1, 10, 60, 240):  # a new start knows nothing but what was saved
            news.RUN.clear()
            self.assertIsNone(news.due(NOW + dt.timedelta(minutes=minutes)))
        self.assertEqual((self.asked, news.load(DAY)), ([], before))

    def test_closing_the_app_halfway_only_finishes_what_was_left(self):
        self.answers = {"chips": {"stories": [raw()]}}
        self.run_now("morning", ["chips"])
        news.change(DAY, lambda d: d["batches"][0].update(finished=""))
        slot, left = news.due(NOW + dt.timedelta(minutes=1))
        self.assertEqual((slot, "chips" in left, len(left)), ("morning", False, len(news.TOPICS) - 1))

    def test_part_of_an_answer_is_kept_and_looked_at_again(self):
        self.answers = {"chips": {"stories": [raw()], "partial": True}}
        d = self.run_now("morning")
        self.assertEqual((len(d["stories"]), d["batches"][0]["failed"], "chips" in d["checked"]), (1, ["chips"], False))
        self.assertEqual(news.due(NOW + dt.timedelta(minutes=10)), ("morning", ["chips"]))

    def test_off_means_off(self):
        self.addCleanup(news.set_auto, True)
        news.set_auto(False)
        self.assertIsNone(news.due(self.at(7)))
        self.assertEqual(news.next_run(self.at(7)), "")

    def test_market_days(self):
        closed = [(2026, 1, 1), (2026, 1, 19), (2026, 2, 16), (2026, 4, 3), (2026, 5, 25), (2026, 6, 19), (2026, 7, 3), (2026, 9, 7), (2026, 11, 26), (2026, 12, 25), (2027, 1, 1), (2027, 3, 26), (2027, 6, 18), (2027, 7, 5), (2027, 12, 24)]
        self.assertEqual([d for d in closed if news.market_day(dt.date(*d))], [])
        self.assertTrue(all(news.market_day(dt.date(*d)) for d in ((2026, 12, 24), (2026, 11, 27), (2027, 12, 31), (2026, 12, 28))))
        self.assertEqual(news.note_for(dt.date(2026, 12, 24)), "Stocks close early today, at 1 PM. Closed tomorrow.")
        self.assertEqual(news.last_close(dt.datetime(2026, 12, 28, 7, tzinfo=news.ET)).date(), dt.date(2026, 12, 24))


class RouteTests(Base):
    def setUp(self):
        super().setUp()
        cc.app.config["TESTING"] = True
        self.http = cc.app.test_client()
        self.answers = {"chips": {"stories": [raw()]}}
        self.sid = self.run_now("morning")["stories"][0]["id"]

    def card(self, **body):
        r = self.http.post(f"/api/news/{DAY}/stories/{self.sid}/card", json=body)
        return r.status_code, r.get_json()

    def test_the_search_looks_in_every_saved_day(self):
        self.clean()

        def add(day, *stories):
            def fill(d):
                for i, s in enumerate(stories):
                    d["stories"].append({**news.clean_story(raw(url=f"https://a.com/{day}{i}", **s), "chips", "morning", SINCE, NOW, keys(f"https://a.com/{day}{i}")), "id": f"{day}_{i}"})
            news.change(day, fill)
        add("2026-12-21", {"headline": "Chip makers rise", "what": "Traders bought. Micron said its aircraft sensors cost $1,250 each.", "tickers": ["AMD"]})
        add(DAY, {"headline": "Idaho plant gets bigger"}, {"headline": "Banks said little", "tickers": ["JPM"], "what": "Nothing.", "why": "", "ask": ""})
        got = lambda q: [(x["day"][-2:], x["says"]) for x in self.http.get("/api/news/search", query_string={"q": q}).get_json()["found"]]
        self.assertEqual(got("micron"), [("22", ""), ("21", "Micron said its aircraft sensors cost $1,250 each.")])  # by the company's name, though only MU is on it
        self.assertEqual(got("MICRON plant"), [("22", "")])
        self.assertEqual(got("$1250"), [("21", "Micron said its aircraft sensors cost $1,250 each.")])
        self.assertEqual([got("ai"), got("a"), got(""), got("micron zebra"), got("(")], [[], [], [], [], []])

    def test_a_story_becomes_a_card_once(self):
        code, d = self.card(title="Micron's Big Bet", ticker="MU", target_date="2026-12-23")
        p = d["project"]
        self.assertEqual((code, p["title"], p["ticker"], p["target_date"], p["stage"], p["busy"]), (200, "Micron's Big Bet", "MU", "2026-12-23", "idea", 0))
        for part in ("Micron will spend more.", "- Budget: $50B", "Why it matters: More supply.", "Question: Is it enough?", "Reuters: https://a.com/one"):
            self.assertIn(part, p["pitch_text"])
        self.assertEqual(d["stories"][0]["project_id"], p["id"])
        self.assertEqual(self.card(title="x", target_date="2026-12-23")[0], 409)
        with cc.with_db() as conn:
            conn.execute("DELETE FROM producer_projects WHERE id = ?", (p["id"],))
            conn.commit()
        self.assertEqual(self.http.get("/api/news").get_json()["stories"][0]["project_id"], "")
        code, d = self.card(title="", ticker="", target_date="2026-12-24")
        self.assertEqual((code, d["project"]["title"], d["project"]["ticker"]), (200, raw()["headline"], "VIDEO"))

    def test_a_card_needs_a_real_day_and_story(self):
        self.assertEqual(self.card(title="x")[0], 400)
        self.assertEqual(self.http.post(f"/api/news/{DAY}/stories/n_gone/card", json={"target_date": "2026-12-23"}).status_code, 404)

    def two_more(self):
        self.answers = {"fintech": {"stories": [raw("https://a.com/hood", "Robinhood pays its CEO in stock", tickers=["HOOD"], what="A big award."),
                                                raw("https://a.com/gold", "Gold jumps again as the dollar slips", tickers=[], what="Up 2%.")]}}
        found = {s["headline"][:4]: s["id"] for s in self.run_now("afternoon")["stories"]}
        return found["Robi"], found["Gold"]

    def test_one_video_can_cover_several_stories(self):
        hood, gold = self.two_more()
        code, d = self.card(title="Two stories", ticker="MU", target_date="2026-12-23", also=[hood, gold, hood, self.sid])
        p = d["project"]
        self.assertEqual((code, p["ticker"], p["tags"]), (200, "MU", ["HOOD"]))
        text = p["pitch_text"]
        self.assertTrue(text.startswith("Micron will spend more."))
        self.assertLess(text.index("ALSO IN THIS VIDEO: Robinhood pays its CEO in stock"), text.index("ALSO IN THIS VIDEO: Gold jumps"))
        self.assertEqual((text.count("ALSO IN THIS VIDEO"), text.count("https://a.com/hood"), text.count("Micron will spend more.")), (2, 1, 1))
        self.assertEqual({s["project_id"] for s in d["stories"]}, {p["id"]})

    def test_a_story_can_go_into_a_video_that_is_already_there(self):
        hood, gold = self.two_more()
        mine = self.card(title="My Micron video", ticker="MU", target_date="2026-12-23")[1]["project"]
        self.http.put(f"/api/pipeline/projects/{mine['id']}", json={"pitch_text": "My own notes", "tags": ["Urgent"]})
        r = self.http.post(f"/api/news/{DAY}/stories/{hood}/card", json={"into": mine["id"], "also": [gold]})
        p = r.get_json()["project"]
        self.assertEqual((r.status_code, p["id"], p["title"], p["ticker"], p["target_date"], p["tags"]), (200, mine["id"], "My Micron video", "MU", "2026-12-23", ["Urgent", "HOOD"]))
        self.assertTrue(p["pitch_text"].startswith("My own notes\n\nALSO IN THIS VIDEO: Robinhood pays"))
        self.assertIn("ALSO IN THIS VIDEO: Gold jumps", p["pitch_text"])
        self.assertEqual(self.http.post(f"/api/news/{DAY}/stories/{hood}/card", json={"into": mine["id"]}).status_code, 409)

    def test_a_story_with_its_own_card_can_be_mentioned_in_another(self):
        hood, gold = self.two_more()
        own = self.http.post(f"/api/news/{DAY}/stories/{hood}/card", json={"target_date": "2026-12-23"}).get_json()["project"]
        d = self.card(title="Both", ticker="MU", target_date="2026-12-24", also=[hood])[1]
        self.assertIn("Robinhood pays", d["project"]["pitch_text"])
        self.assertEqual(next(s for s in d["stories"] if s["id"] == hood)["project_id"], own["id"])

    def test_nothing_is_saved_when_a_story_or_video_is_gone(self):
        self.assertEqual(self.card(title="x", target_date="2026-12-23", also=["n_gone"])[0], 404)
        self.assertEqual(self.card(into="gone")[0], 404)
        self.assertEqual(self.http.get("/api/news").get_json()["stories"][0]["project_id"], "")

    def test_the_pdf_page_is_safe_to_print(self):
        data = news.load(DAY)
        data["stories"][0]["headline"] = "<script>x</script>"
        self.assertNotIn("<script>", news.page(data))
        self.assertIn("No news yet", news.page({**data, "stories": []}))

    def test_a_ticker_finds_the_logo_filed_under_the_company_name(self):
        with mock.patch.object(cc.mot, "fetch_ticker_logo", return_value="") as asked:
            self.http.get("/api/ticker-logo/ANT")
            self.http.get("/api/ticker-logo/MUX")
        cc._TICKER_LOGO_MISSES.difference_update({"ANT", "MUX"})
        self.assertEqual([c.args[0] for c in asked.call_args_list], ["ANTHROPIC", "MUX"])

    def test_no_prices_is_not_an_error(self):
        with mock.patch.object(news, "prices", side_effect=OSError("offline")):
            r = self.http.get("/api/news/prices")
        self.assertEqual((r.status_code, r.get_json()["ok"]), (200, False))

    def test_premarket_moves_are_from_the_last_close(self):
        q = {"symbol": "NVDA", "code": 0, "last": "140.81", "change_pct": "+4.36%", "curmktstatus": "PRE_MKT", "ExtendedMktQuote": {"last": "1,140.87", "change_pct": "+0.04%"}}
        got = lambda **more: news.read_quotes({"FormattedQuoteResult": {"FormattedQuote": [{**q, **more}, {"symbol": "ZZ", "code": 1}]}})["stocks"]
        self.assertEqual([(r["price"], r["pct"], r["premarket"]) for r in got()], [(1140.87, 0.04, True)])
        self.assertEqual([(r["price"], r["pct"], r["premarket"]) for r in got(curmktstatus="REG_MKT", change_pct="UNCH")], [(140.81, 0.0, False)])


if __name__ == "__main__":
    unittest.main()
