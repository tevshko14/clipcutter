"""What to do next on the channel, with made-up uploads."""

import datetime as dt
import unittest
from unittest import mock

import cc_moves as mv
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)  # a Friday, its week starts Dec 21
WEEK = dt.date(2026, 12, 21)


def up(ticker, watch, ago, title="", kind="Video", today=TODAY):
    d = today - dt.timedelta(days=ago)
    return {"id": f"{ticker}{kind}{d}", "title": title or f"{ticker} {ago}", "ticker": ticker, "type": kind, "date": d.isoformat(), "watch": watch, "views": 1000, "rev": 1.0, "sec": 600, "ctr": 5.0, "subs": 1}


def channel(good=6, first=12, every=9):
    """Usual uploads on a few stocks, and one that beats them."""
    return [up(t, 100 + d % 7, d) for i, t in enumerate(("AAA", "BBB", "CCC")) for d in range(9 + i, 110, 12)] + [up("GOOD", 300 + i, first + every * i) for i in range(good)]


def keys(vs, today=TODAY, **more):
    return [m["key"] for m in mv.moves(vs, today, today, **more)]


class Heading(unittest.TestCase):
    def way(self, *watch, ago=10, fresh=()):
        """watch: the oldest first."""
        of = [{"watch": w, "day": TODAY - dt.timedelta(days=ago + 7 * (len(watch) - 1 - i))} for i, w in enumerate(watch)]
        return mv.heading(of, TODAY, [{"watch": f} for f in fresh])

    def test_the_last_three_against_the_four_before(self):
        self.assertEqual([self.way(*w)["way"] for w in ((100, 100, 100, 100, 50, 60, 70), (100, 100, 100, 100, 150, 160, 170), (100, 100, 100, 100, 90, 110, 100))], ["cooling", "rising", "steady"])
        h = self.way(100, 200, 100, 100, 50, 60, 70)
        self.assertEqual((h["now"], h["was"], h["times"]), (60, 100, 0.6))

    def test_one_flop_or_one_hit_is_no_direction(self):
        self.assertEqual([self.way(100, 100, 100, 100, *w)["way"] for w in ((100, 10, 100), (100, 900, 100))], ["steady", "steady"])

    def test_too_few_say_nothing_and_old_ones_are_not_now(self):
        self.assertEqual(self.way(100, 100, 100, 50, 50, 50)["way"], "")
        self.assertEqual(self.way(100, 100, 100, 100, 50, 60, 70, ago=mv.CURRENT + 1)["way"], "quiet")

    def test_a_new_video_that_already_did_well_stops_cooling(self):
        self.assertEqual([self.way(100, 100, 100, 100, 50, 60, 70, fresh=f)["way"] for f in ((40,), (90,))], ["cooling", "steady"])

    def test_the_peak_is_a_run_and_not_one_hit(self):
        p = self.way(300, 310, 320, 330, 340, 10, 10, 10, 9000, 10, 10)["peak"]
        self.assertEqual((p["watch"], p["now"]), (320, False))
        p = self.way(100, 100, 500, 510, 520, 100, 100, 100)["peak"]
        self.assertEqual(p["watch"], 505, "never less than the four before that are shown next to it")
        self.assertTrue(self.way(10, 10, 300, 310, 320, 330, 340)["peak"]["now"])


class Moves(unittest.TestCase):
    def test_a_good_stock_is_due_after_a_week(self):
        self.assertEqual(keys(channel(first=12)), ["due:GOOD"])
        m = mv.moves(channel(first=12), TODAY, TODAY)[0]
        self.assertEqual((m["days"], m["n"], m["above"], m["sure"]), (12, 6, 6, "strong"))
        self.assertTrue(m["range"]["low"] < m["range"]["mid"] < m["range"]["high"])

    def test_not_when_one_just_came_out_even_if_the_numbers_do_not_have_it(self):
        self.assertEqual(keys(channel(first=12) + [up("GOOD", 50, 3)]), [])
        self.assertEqual(keys(channel(first=12), newer=[{"title": "New", "ticker": "GOOD", "date": "2026-12-23"}]), [])
        self.assertEqual(keys(channel(first=12), newer=[{"title": "Planned", "ticker": "GOOD", "date": "2026-12-28"}]), ["due:GOOD"])

    def test_a_cooling_stock_is_told_to_ease_off_and_never_due(self):
        vs = channel(good=0) + [up("GOOD", w, 12 + 9 * i) for i, w in enumerate((130, 140, 150, 400, 410, 420, 430))]
        self.assertEqual(keys(vs), ["hold:GOOD"])

    def test_old_glory_does_not_count(self):
        vs = channel(good=0) + [up("GOOD", 900, mv.BACK + 10 + 9 * i) for i in range(8)]
        self.assertEqual(keys(vs), [])

    def test_the_dots_say_the_same_as_videos_by_stock(self):
        vs = channel()
        ways = mv.mark(mv.trends(vs, TODAY, TODAY), vs, TODAY, TODAY)
        self.assertTrue(all(d["times"] > 1 for d in ways["GOOD"]["dots"]))
        page = {d["id"]: d["times"] for r in mv.advice.page(vs, TODAY, TODAY)["kinds"]["Video"]["rows"] for d in r["dots"]}
        mine = {d["id"]: d["times"] for h in ways.values() for d in h["dots"]}
        self.assertEqual({k: mine[k] for k in page}, page)
        self.assertEqual(len(mv.trends(vs + [up("AAA", 100, 700), up("AAA", 100, 740)], TODAY, TODAY)["AAA"]["dots"]), len(ways["AAA"]["dots"]) + 1, "two years")

    def test_every_label_has_a_line_with_all_its_videos(self):
        vs = channel() + [up("ONE", 80, 40), up("NEWS", 90, 3), up("5 STOCKS", 70, 50), up("GONE", 500, 800), up("GOOD", 50, 2)]
        d = mv.lines(vs, TODAY, TODAY, "Video")
        rows = d["rows"]
        self.assertEqual(({"ONE", "NEWS", "5 STOCKS", "GOOD"} <= set(rows), "GONE" in rows, d["older"]), (True, False, 1))
        self.assertEqual((rows["ONE"]["few"], rows["ONE"]["now"], rows["ONE"]["way"], rows["5 STOCKS"]["named"], rows["GOOD"]["named"]), (80, None, "", False, True))
        self.assertEqual((rows["NEWS"]["dots"], len(rows["NEWS"]["fresh"]), rows["NEWS"]["few"]), ([], 1, 90), "too new to count, but there")
        self.assertEqual(sum(r["shown"] for r in rows.values()), len(vs) - 1)
        was = mv.lines([up("OLD", 100 + i, 200 + 9 * i) for i in range(4)] + [up("OLD", 100, 740 + i) for i in range(5)], TODAY, TODAY, "Video")["rows"]["OLD"]
        self.assertEqual((was["shown"], was["before"], was["way"], was["peak"]["now"]), (4, 5, "quiet", False))
        self.assertNotIn("5 STOCKS", mv.trends(vs, TODAY, TODAY), "the moves still only know stocks")

    def test_shows_get_lines_of_their_own_and_count_after_two_days(self):
        vs = channel() + [up("LATE SHOW", w, 3 + 7 * i, kind="Livestream") for i, w in enumerate((300, 310, 320, 900, 910, 920, 930))]
        d = mv.lines(vs, TODAY, TODAY, "Livestream")
        self.assertEqual(list(d["rows"]), ["LATE SHOW"])
        self.assertEqual((d["rows"]["LATE SHOW"]["way"], d["rows"]["LATE SHOW"]["now"], d["rows"]["LATE SHOW"]["fresh"]), ("cooling", 310, []))
        self.assertNotIn("LATE SHOW", mv.lines(vs, TODAY, TODAY, "Video")["rows"])

    def test_a_kind_of_story_needs_a_record_and_a_rest(self):
        talks = [up(t, 400, ago, f"I asked the CEO {ago}") for t, ago in (("AAA", 31), ("BBB", 40), ("CCC", 50))]
        told = lambda vs, **more: [k for k in keys(vs, **more) if k == "interview:"]
        self.assertEqual(told(channel(good=0) + talks), [], "three are too few")
        talks.append(up("BBB", 400, 60, "EXCLUSIVE interview"))
        self.assertEqual(told(channel(good=0) + talks), ["interview:"])
        self.assertEqual(told(channel(good=0) + talks, newer=[{"title": "I asked them again", "ticker": "CCC", "date": "2026-12-10"}]), [])
        self.assertEqual(told(channel(good=0) + talks, drop=["interview"]), [])

    def test_trades_are_told_from_other_titles(self):
        money = mv.STORIES["money"]
        self.assertTrue(all(map(money, ("I Just Bought More of This Stock", "Why I SOLD Part of My GOOD Position", "I'd DOUBLE My Position At THIS Level", "I’m BUYING This AI Stock"))))
        self.assertFalse(any(map(money, ("FIVE STOCKS I'm BUYING NOW", "Is it Time To BUY UBER?", "My Predictions", "Big Funds Short Nebius"))))

    def test_too_little_history_says_nothing(self):
        self.assertEqual((keys([]), keys(channel()[:5])), ([], []))
        self.assertIsNone(mv.ranges(channel()[:5], TODAY, TODAY)("AAA"))

    def test_only_what_was_known_then(self):
        """Later uploads change nothing about an earlier week, or the replay would be cheating."""
        vs, then = channel(first=20), TODAY - dt.timedelta(days=30)
        self.assertEqual(mv.moves(vs, then, then), mv.moves([v for v in vs if v["date"] < then.isoformat()], then, then))
        r = mv.replay(vs, TODAY, TODAY)
        self.assertEqual(r["followed"]["n"] + r["other"]["n"], len(vs) - sum(v["date"] >= WEEK.isoformat() for v in vs))
        self.assertEqual(r["followed"]["n"], r["followed"]["above"])


class Page(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        self.http, self.vs, self.today, self.read, self.ups = cc.app.test_client(), channel(first=12), TODAY, TODAY, []
        for p in (mock.patch.object(cc.numbers, "videos", lambda: self.vs), mock.patch.object(cc.numbers, "taken", lambda vs: self.read),
                  mock.patch.object(cc.news, "now_et", lambda: dt.datetime.combine(self.today, dt.time(9))), mock.patch.object(mv, "newer", lambda vs, today: self.ups),
                  mock.patch.object(cc.prod, "list_projects", lambda: self.cards)):
            p.start()
            self.addCleanup(p.stop)
        self.cards = []
        mv._tables()
        mv.switch(True)
        with mv.with_db() as conn:
            conn.execute("DELETE FROM channel_moves")
            conn.commit()

    def get(self):
        return self.http.get("/api/channel/moves").get_json()

    def post(self, **body):
        return self.http.post("/api/channel/moves", json=body)

    def state(self, d):
        return [(m["key"], m["result"]["state"]) for m in d["moves"]]

    def test_a_week_keeps_its_moves(self):
        self.assertEqual(self.state(self.get()), [("due:GOOD", "open")])
        self.ups = [{"id": "new", "title": "GOOD again", "ticker": "GOOD", "date": "2026-12-26"}]
        self.today = dt.date(2026, 12, 26)
        self.assertEqual(self.state(self.get()), [("due:GOOD", "waiting")])

    def test_what_he_made_is_scored_once_it_has_numbers(self):
        self.get()
        made = up("GOOD", 500, -1)
        self.vs, self.today = self.vs + [made], dt.date(2027, 1, 5)
        self.read = self.today
        d = self.get()
        self.assertEqual([(m["key"], m["result"]["state"], m["result"]["title"]) for m in d["past"]], [("due:GOOD", "done", made["title"])])
        self.assertGreater(d["past"][0]["result"]["times"], 1)

    def test_a_video_from_before_the_move_is_not_its_doing(self):
        self.vs = self.vs + [up("GOOD", 500, 4)]
        self.get()
        self.today = dt.date(2027, 1, 5)
        self.assertEqual(self.get()["past"], [])

    def test_a_move_not_made_says_so(self):
        self.get()
        self.today = dt.date(2026, 12, 28)
        self.assertEqual([m["result"]["state"] for m in self.get()["past"]], ["missed"])

    def test_skip_and_put_back(self):
        self.get()
        self.assertEqual(self.state(self.post(key="due:GOOD", skip=True).get_json()), [("due:GOOD", "skipped")])
        self.read = dt.date(2026, 12, 26)  # new numbers don't bring it back
        self.assertEqual(self.state(self.get()), [("due:GOOD", "skipped")])
        self.assertEqual(self.state(self.post(key="due:GOOD", skip=False).get_json()), [("due:GOOD", "open")])
        self.assertEqual((self.post(key="due:NONE").status_code, self.post().status_code), (404, 400))

    def test_new_numbers_bring_new_moves(self):
        self.get()
        self.vs = channel(good=0) + [up("GOOD", w, 12 + 9 * i) for i, w in enumerate((130, 140, 150, 400, 410, 420, 430))]
        self.assertEqual(self.state(self.get()), [("due:GOOD", "open")], "the same export, the same moves")
        self.read = dt.date(2026, 12, 26)
        self.assertEqual(self.state(self.get()), [("hold:GOOD", "open")])

    def test_a_kind_that_keeps_failing_stops(self):
        with mv.with_db() as conn:
            for i in range(5):
                week = WEEK - dt.timedelta(weeks=3 + i)
                conn.execute("INSERT INTO channel_moves (week, key, at, read, data) VALUES (?,?,?,?,?)", (week.isoformat(), "due:AAA", week.isoformat(), week.isoformat(), '{"kind": "due", "ticker": "AAA"}'))
                self.vs.append({**up("AAA", 20, 0), "id": f"flop{i}", "date": (week + dt.timedelta(days=2)).isoformat()})
            conn.commit()
        d = self.get()
        self.assertEqual((d["stopped"], self.state(d)), (["due"], []))

    def test_a_planned_card_is_shown_instead_of_a_new_one(self):
        self.cards = [{"id": "p1", "ticker": "GOOD", "title": "Mine", "target_date": "2026-12-27", "stage": "idea"}, {"id": "p0", "ticker": "GOOD", "title": "Old", "target_date": "2026-12-01", "stage": "idea"}]
        self.assertEqual(self.get()["moves"][0]["card"], {"id": "p1", "title": "Mine", "date": "2026-12-27"})

    def test_switched_off_everything_else_is_as_before(self):
        rows = lambda: self.http.get("/api/channel/advice").get_json()["kinds"]["Video"]["rows"]
        self.assertIn("way", rows()[0])
        self.assertEqual(self.post(on=False).get_json(), {"ok": True, "on": False})
        self.assertNotIn("way", rows()[0])
        self.assertEqual((self.get()["on"], mv.beside_ideas(self.vs, TODAY, TODAY)("GOOD")), (False, {}))
        self.assertTrue(self.post(on=True).get_json()["on"])


if __name__ == "__main__":
    unittest.main()
