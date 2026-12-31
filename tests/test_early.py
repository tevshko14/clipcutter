"""How new uploads do in their first days, with a made-up channel and no internet."""

import datetime as dt
import unittest
from unittest import mock

import cc_early as ea
import cc_numbers as nb
import clipcutter as cc

NOW = dt.datetime(2026, 12, 25, 12, tzinfo=dt.timezone.utc).timestamp()
DAY = 86400


def entry(vid, views, age, title="A video &amp; more"):
    when = dt.datetime.fromtimestamp(NOW - age * DAY, dt.timezone.utc).isoformat()
    return f'<entry><yt:videoId>{vid}</yt:videoId><title>{title}</title><published>{when}</published><media:statistics views="{views}"/></entry>'


class Early(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        ea._tables()
        nb._state("channel_id", "UC" + "a" * 22)
        with ea.with_db() as conn:
            conn.execute("DELETE FROM channel_uploads")
            conn.execute("DELETE FROM channel_counts")
            conn.execute("DELETE FROM channel_state WHERE name LIKE 'counts_%'")
            conn.commit()
        self.feeds = {"UULF": "", "UULV": "", "UUSH": ""}
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        text = self.feeds[url.split("playlist_id=")[1][:4]]
        if text is None:
            raise OSError("404")
        return text

    def look(self, now=NOW):
        return ea.look("https://www.youtube.com/@someone", self.get, now)

    def kept(self, vid):
        with ea.with_db() as conn:
            return [(round((r["at"] - NOW) / 3600), r["views"]) for r in conn.execute("SELECT at, views FROM channel_counts WHERE video = ? ORDER BY at", (vid,)).fetchall()]

    def put(self, vid, age, counts, kind="Video"):
        """An upload this many days old, with (age in days, views) looks."""
        with ea.with_db() as conn:
            conn.execute("INSERT INTO channel_uploads VALUES (?,?,?,?)", (vid, kind, vid, NOW - age * DAY))
            conn.executemany("INSERT INTO channel_counts VALUES (?,?,?)", [(vid, NOW - (age - a) * DAY, n) for a, n in counts])
            conn.commit()

    def view(self, saved=(), kind="Video"):
        return ea.view(list(saved), lambda *a: "MU", NOW)["kinds"][kind]

    def test_a_look_keeps_every_kind_and_leaves_a_planned_stream_out(self):
        self.feeds.update(UULF=entry("v1", 500, 1), UULV=entry("s1", 0, 0.1) + entry("s2", 900, 2), UUSH=entry("h1", 30, 1))
        self.assertEqual(self.look(), 4)
        self.assertEqual([self.kept(v) for v in ("v1", "s1", "s2", "h1")], [[(0, 500)], [], [(0, 900)], [(0, 30)]])
        self.assertEqual(len(self.asked), 3, "one small request for each kind")
        self.assertEqual(self.view()["uploads"][0]["title"], "A video & more")

    def test_an_old_upload_is_kept_once_a_day(self):
        self.feeds["UULF"] = entry("new", 500, 1) + entry("old", 900, 20)
        for h in (0, 6, 12, 21):
            self.look(NOW + h * 3600)
        self.assertEqual([len(self.kept("new")), len(self.kept("old"))], [4, 2])

    def test_one_feed_that_fails_does_not_cost_the_others_and_is_tried_again(self):
        self.feeds.update(UULF=entry("v1", 500, 1), UULV=None)
        self.assertEqual(self.look(), 1)
        self.assertEqual([ea.due(NOW + s) for s in (60, ea.AGAIN)], [False, True])
        self.feeds["UULV"] = entry("s1", 5, 1)
        self.look(NOW + ea.AGAIN)
        self.assertEqual([ea.due(NOW + ea.AGAIN + s) for s in (60, ea.AGAIN, ea.EVERY)], [False, False, True])
        self.feeds = dict.fromkeys(self.feeds)
        with self.assertRaises(ValueError):
            self.look()

    def test_views_at_an_age_come_from_the_looks_around_it(self):
        looks = lambda *of: [(a * DAY, n) for a, n in of]
        self.assertEqual(ea.at_age(0, looks((0.9, 900), (1.1, 1100)), 1), 1000)
        self.assertEqual(ea.at_age(0, looks((0.9, 900), (1, 950), (1.1, 1100)), 1), 950)
        self.assertIsNone(ea.at_age(0, looks((0.2, 100), (1.1, 1100)), 1), "too far apart to say")
        self.assertIsNone(ea.at_age(0, looks((2, 100), (3, 1100)), 1), "not followed from the start")
        self.assertIsNone(ea.at_age(0, looks((0.9, 900)), 1), "not that old yet")

    def test_an_upload_is_compared_at_its_own_age(self):
        for i in range(5):
            self.put(f"v{i}", 10 + i, [(0.9, 1000), (1.1, 1000), (1.9, 2000), (2.1, 2000)])
        self.put("hot", 1.5, [(0.9, 3000), (1.1, 3000), (1.5, 3600)])
        hot = self.view()["uploads"][0]
        self.assertEqual((hot["against"], hot["label"], hot["views"], hot["marks"]["1"], hot["marks"]["2"], hot["next"]), ({"days": 1, "times": 3, "usual": 1000, "of": 5}, "MU", 3600, 3000, None, 2))

    def test_too_few_to_compare_with_says_nothing(self):
        for i in range(4):
            self.put(f"v{i}", 5, [(0.9, 1000), (1.1, 1000)])
        self.put("hot", 1.5, [(0.9, 3000), (1.1, 3000)])
        v = self.view()
        self.assertEqual((v["uploads"][0]["against"], v["known"]["1"]), (None, 5))

    def test_a_week_old_upload_is_compared_with_where_the_others_ended(self):
        saved = [{"id": f"o{i}", "title": "x", "type": "Video", "ticker": "SOFI", "date": "2026-12-01", "views": 1000} for i in range(6)] + [{"id": "past", "title": "x", "type": "Video", "ticker": "SOFI", "date": "2026-08-01", "views": 9}]
        self.put("o0", 8, [(7.9, 1500)])
        self.put("young", 5, [(4.9, 900)])
        self.put("hot", 2, [(1.9, 2000)])
        hot, young, old = self.view(saved)["uploads"]
        self.assertEqual((young["against"], old["against"], old["label"]), (None, {"days": 0, "times": 1.5, "usual": 1000, "of": 5}, "SOFI"))
        self.assertEqual(hot["against"]["times"], 2, "already past where the others ended")

    def test_a_livestream_is_compared_after_two_days(self):
        saved = [{"id": f"o{i}", "title": "x", "type": "Livestream", "ticker": "SHOW", "date": "2026-12-01", "views": 1000} for i in range(5)]
        self.put("three", 3, [(2.9, 500)], "Livestream")
        self.put("new", 1, [(0.9, 500)], "Livestream")
        got = self.view(saved, "Livestream")
        self.assertEqual({u["id"]: u["against"] for u in got["uploads"]}, {"new": None, "three": {"days": 0, "times": 0.5, "usual": 1000, "of": 5}})
        self.assertEqual((got["days"], self.view(saved)["days"]), (2, 7))

    def test_counts_that_were_read_too_early_are_not_where_others_ended(self):
        save = lambda i, day, views: {"id": i, "title": i, "type": "Video", "ticker": "SOFI", "date": day, "views": views}
        saved = [save(f"o{i}", "2026-11-20", 1000) for i in range(5)] + [save(f"n{i}", "2026-12-09", 10) for i in range(9)]
        self.put("mine", 8, [(7.9, 1500)])
        got = ea.view(saved, lambda *a: "MU", NOW, read=dt.date(2026, 12, 10))["kinds"]["Video"]["uploads"]
        self.assertEqual(next(u for u in got if u["id"] == "mine")["against"], {"days": 0, "times": 1.5, "usual": 1000, "of": 5})

    def test_older_ones_of_these_weeks_come_from_the_export(self):
        save = lambda i, day, views=1000: {"id": i, "title": i, "type": "Video", "ticker": "SOFI", "date": day, "views": views}
        saved = [save(f"o{i}", "2026-11-20") for i in range(5)] + [save("missing", "2026-12-10", 1500), save("both", "2026-12-20", 700)]
        self.put("both", 5, [(4.9, 900)])
        got = ea.view(saved, lambda *a: "MU", NOW, read=dt.date(2026, 12, 25))["kinds"]["Video"]["uploads"]
        self.assertEqual([(u["id"], u["views"], u["saved"]) for u in got], [("both", 900, False), ("missing", 1500, True)], "each once, and the public count is the newer one")
        self.assertEqual((got[1]["against"], got[1]["line"], got[1]["day"], got[1]["marks"]["1"]), ({"days": 0, "times": 1.5, "usual": 1000, "of": 5}, [], None, None))

    def test_every_day_is_compared_until_the_week_is_over(self):
        saved = [{"id": f"o{i}", "title": "x", "type": "Video", "ticker": "SOFI", "date": "2026-12-10", "views": 1000} for i in range(8)]
        grown = [(1, 500), (2, 800), (3, 900), (4, 950), (5, 980), (6, 990), (7, 1000)]
        for i in range(3):
            self.put(f"o{i}", 15, grown)
        self.put("done", 7.5, [(a, 2 * n) for a, n in grown])
        self.put("hot", 2.1, [(1, 1000), (2, 1200), (2.1, 1210)])
        self.put("today", 0.5, [(0.5, 100)])
        today, hot, done = self.view(saved)["uploads"][:3]
        self.assertEqual((today["against"], today["daily"], today["next"]), (None, {}, 1), "nothing before a full day")
        self.assertEqual((hot["daily"], hot["against"]["days"], hot["final"], hot["next"]), ({"1": 2.0, "2": 1.5}, 2, False, 3), "the newest day counts, the ones before stay to see")
        self.assertEqual((list(done["daily"].values()), done["final"]), ([2.0] * 7, True))
        self.assertEqual({a: round(u["usual"]) for a, u in self.view(saved)["usual"].items() if a in "17"}, {"1": 500, "7": 1000}, "half of a week's views come on the first day")

    def test_growth_needs_three_for_every_day(self):
        m = lambda **k: {a: k.get(f"d{a}") for a in ea.AGES}
        self.assertEqual(ea.growth([m(d6=90, d7=100)] * 3 + [m(d5=45, d6=90)] * 2), {7: 1.0, 6: 0.9})
        self.assertEqual(ea.growth([]), {7: 1.0})
        self.assertEqual(ea.growth([m(d6=101, d7=100)] * 3)[6], 1.0, "YouTube takes views back now and then")

    def test_the_usual_moves_on_without_an_export(self):
        saved = [{"id": f"o{i}", "title": "x", "type": "Video", "ticker": "SOFI", "date": "2026-10-10", "views": 1000} for i in range(9)]
        self.assertEqual(self.view(saved)["usual"]["7"]["usual"], 1000)
        for i in range(8):
            self.put(f"n{i}", 10, [(9.9, 3000)])
        self.assertEqual({k: v for k, v in self.view(saved)["usual"]["7"].items() if k in ("usual", "of")}, {"usual": 3000, "of": 8})

    def test_new_ones_are_open_dots_next_to_their_stock(self):
        saved = [{"id": f"o{i}", "title": "x", "type": "Video", "ticker": "SOFI", "date": "2026-12-10", "views": 1000} for i in range(8)]
        self.put("hot", 8, [(7.9, 2000)])
        self.put("o1", 15, [(14.9, 1000)])
        page = {"kinds": {"Video": {"rows": [{"label": "SOFI", "say": "more", "ratio": 2, "last": "2026-12-10", "dots": [{"id": "o1"}]}]}}}
        got = ea.beside_advice(page, ea.view(saved, lambda *a: "MU", NOW), {v["id"] for v in saved})["kinds"]["Video"]
        self.assertEqual([(r["label"], r["say"], len(r["dots"]), r.get("fresh")) for r in got["rows"]], [("SOFI", "more", 1, None), ("MU", "early", 1, 1)], "nothing twice, and no verdict moves")
        self.assertEqual((got["rows"][1]["dots"][0]["times"], got["early"]), (2, 1))

    def test_the_last_24_hours(self):
        self.put("v", 3, [(1.75, 1000), (2, 1100), (2.5, 1300), (3, 1600)])
        self.put("once", 3, [(3, 1600)])
        self.put("today", 0.9, [(0.1, 100), (0.9, 1600)])
        self.assertEqual({u["id"]: u["day"] for u in self.view()["uploads"]}, {"v": 500, "once": None, "today": None}, "never more than it has")

    def test_the_page_and_the_button(self):
        self.feeds["UULF"] = entry("v1", 500, 1)
        web = cc.app.test_client()
        with mock.patch.object(ea.look, "__defaults__", (self.get, None)), mock.patch.object(cc.numbers, "videos", return_value=[]):
            self.assertIsNone(web.get("/api/channel/new").get_json()["read"])
            self.assertEqual(self.asked, [], "opening the page asks YouTube nothing")
            self.assertTrue(web.post("/api/channel/new", json={}).get_json()["read"])
            web.post("/api/channel/new", json={})
            self.assertEqual(len(self.asked), 3, "a second click right away asks nothing")
            with ea.with_db() as conn:
                conn.execute("DELETE FROM channel_state WHERE name LIKE 'counts_%'")
                conn.commit()
            self.feeds = dict.fromkeys(self.feeds)
            self.assertEqual(web.post("/api/channel/new", json={}).status_code, 502)


if __name__ == "__main__":
    unittest.main()
