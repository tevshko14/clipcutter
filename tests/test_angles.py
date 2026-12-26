"""Whether there's enough for a new video, and what it would be about. All companies and news are made up."""
import datetime as dt
import json
import unittest
from unittest import mock

import cc_angles as an
import clipcutter as cc

NOW = dt.datetime(2026, 12, 25, 9, tzinfo=an.news.ET)
TODAY, LAST = NOW.date(), "2026-12-10"
SCRIPT = ("Let's get into the news. Goodbank grew its members to 14.2 million, and deposits rose 31% to $22 billion. "
          "I think the market is missing how sticky those deposits are. ") * 12
TOLD = [{"title": "Goodbank is growing", "date": LAST, "text": SCRIPT}]


def fact(i, day="2026-12-20", weight=2, **more):
    return {"id": f"f{i}", "headline": f"Goodbank does thing number {i}", "what": "It said so in a filing.", "url": f"https://wire.test/story/{i}", "source": "Wire",
            "date": day, "status": "confirmed", "covered": "", "weight": weight, **more}


def answer(*facts, angles=None, coming=()):
    return {"stories": list(facts), "coming": list(coming),
            "angles": angles if angles is not None else [{"question": "Is Goodbank changing?", "why": "It moved.", "facts": [f["id"] for f in facts], "points": ["One", "Two"], "repeats": "", "missing": ""}]}


def clean(a, told=TOLD, seen=None):
    return an.clean(a, seen if seen is not None else {f"wire.test/story/{i}" for i in range(12)}, told, LAST, TODAY)


FULL = [fact(1, weight=3), fact(2), fact(3), fact(4, day="2026-11-10")]


class Enough(unittest.TestCase):
    def test_enough_new_facts_carry_a_video(self):
        d = clean(answer(*FULL))
        self.assertEqual((d["verdict"], d["angles"][0]["new"], d["angles"][0]["fresh"]), ("enough", 4, 3))

    def test_without_a_lead_or_without_news_it_is_thin(self):
        self.assertEqual(clean(answer(fact(1), *FULL[1:]))["verdict"], "thin")
        self.assertEqual(clean(answer(*[{**f, "date": "2026-11-10"} for f in FULL]))["verdict"], "thin")

    def test_what_he_left_out_the_day_before_is_still_new(self):
        d = clean(answer(*[{**f, "date": "2026-12-09"} for f in FULL]))
        self.assertEqual((d["verdict"], d["angles"][0]["fresh"]), ("enough", 4))

    def test_a_mention_or_nothing_is_not_enough(self):
        self.assertEqual(clean(answer(fact(1, weight=1), fact(2, weight=1)))["verdict"], "no")
        self.assertEqual((clean(answer(angles=[]))["verdict"], clean(answer(*FULL, angles=[]))["verdict"]), ("no", "no"))

    def test_the_better_angle_comes_first_whatever_the_ai_says(self):
        d = clean(answer(*FULL, angles=[{"question": "Small one?", "facts": ["f2"]}, {"question": "Big one?", "facts": ["f1", "f2", "f3", "f4"]}]))
        self.assertEqual([a["question"] for a in d["angles"]], ["Big one?", "Small one?"])


class Trust(unittest.TestCase):
    def test_a_fact_without_a_link_the_search_showed_is_dropped(self):
        d = clean(answer(*FULL), seen={"wire.test/story/1"})
        self.assertEqual(([f["id"] for f in d["facts"]], d["angles"][0]["facts"], d["verdict"]), (["f1"], ["f1"], "no"))
        self.assertEqual(clean(answer(*FULL), seen=set())["angles"], [])

    def test_a_date_in_the_future_or_a_broken_answer_is_not_believed(self):
        self.assertEqual(clean(answer(fact(1, day="2027-03-01")))["facts"][0]["date"], "")
        self.assertEqual(clean({"stories": ["x", {"id": "f1"}], "angles": "none", "coming": [3]})["facts"], [])
        self.assertEqual(clean(answer(fact(1, weight="high")))["facts"][0]["weight"], 1)

    def test_only_real_dates_ahead_come_up(self):
        d = clean(answer(coming=[{"date": "2027-01-26", "what": "Earnings"}, {"date": "2026-12-01", "what": "Old"}, {"date": "soon", "what": "?"}]))
        self.assertEqual(d["coming"], [{"date": "2027-01-26", "what": "Earnings", "sure": False}])


    def test_the_ai_must_look_for_what_sinks_its_own_angle(self):
        self.assertIn("try to sink your best angles", an.build("GOOD", [], [], NOW))
        d = clean(answer(*FULL, angles=[{"question": "Is it safe?", "facts": ["f1"], "counter": "It was approved in July."}]))
        self.assertEqual(d["angles"][0]["counter"], "It was approved in July.")


class Told(unittest.TestCase):
    def test_a_quote_that_is_in_the_script_counts_as_told(self):
        d = clean(answer(fact(1, covered="the market is missing how sticky those deposits are"), *FULL[1:]))
        self.assertEqual((d["facts"][0]["covered"], d["angles"][0]["told"]), ({"title": "Goodbank is growing", "date": LAST}, 1))

    def test_the_same_figures_are_told_even_if_the_ai_missed_it(self):
        self.assertEqual(clean(answer(fact(1, what="Members reached 14.2 million and deposits grew 31%.")))["facts"][0]["covered"]["date"], LAST)
        self.assertIsNone(clean(answer(fact(1, what="Members reached 15.1 million and deposits grew 31%.")))["facts"][0]["covered"])

    def test_a_quote_nobody_can_find_is_still_a_warning(self):
        self.assertEqual(clean(answer(fact(1, covered="something the script never said at all")))["facts"][0]["covered"], {"title": "", "date": ""})

    def test_an_older_video_with_the_same_subject_is_named_but_only_if_it_exists(self):
        old = [{"title": "WARNING: This Could CRUSH Goodbank...", "date": "2026-01-10"}]
        asks = lambda t: clean_with(old, [{"question": "Q?", "facts": ["f1"], "before": t}])["angles"][0]["before"]
        clean_with = lambda titles, angles: an.clean(answer(*FULL, angles=angles), {f"wire.test/story/{i}" for i in range(12)}, TOLD, LAST, TODAY, titles)
        self.assertEqual((asks(old[0]["title"]), asks("2026-01-10: " + old[0]["title"]), asks("Never made")), (old[0], old[0], None))
        prompt = an.build("GOOD", old + [{"title": "Ages ago", "date": "2024-01-10"}], [], NOW, [{"title": "LIVE: cards get capped", "date": "2026-01-10"}])
        self.assertTrue(old[0]["title"] in prompt and "cards get capped" in prompt and "Ages ago" not in prompt)

    def test_years_and_small_counts_are_no_figures(self):
        self.assertEqual(an._figures("In 2026 it had 3 deals, 14.2 million members, $22 billion and 31%"), {"14.2m", "$22b", "31%"})


class Keeping(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        self.http, self.now, self.ups, self.asked = cc.app.test_client(), NOW, [], []
        self.moves = [{"key": "due:GOOD", "kind": "due", "ticker": "GOOD", "week": "2026-12-21", "skipped": False}, {"key": "hold:COOL", "kind": "hold", "ticker": "COOL", "week": "2026-12-21", "skipped": False},
                      {"key": "interview:", "kind": "interview", "week": "2026-12-21", "skipped": False}]
        self.search = lambda prompt, claude: (self.asked.append(prompt), (answer(*FULL), {f"wire.test/story/{i}" for i in range(12)}))[1]
        now = lambda: [threads.join() for threads in self.started]
        self.started, self.wait = [], now
        real = an.threading.Thread

        def thread(**k):
            self.started.append(real(**k))
            return self.started[-1]
        vs = [{"id": "v1", "title": "Goodbank is growing", "date": LAST, "ticker": "GOOD", "type": "Video"}]
        for p in (mock.patch.object(cc.numbers, "videos", lambda: vs), mock.patch.object(cc.news, "now_et", lambda: self.now), mock.patch.object(cc.next_moves, "this_week", lambda today: self.moves),
                  mock.patch.object(an.moves, "newer", lambda vs, today: self.ups), mock.patch.object(an.news, "search", lambda p, c: self.search(p, c)), mock.patch.object(an.news, "_claude", lambda: "claude"),
                  mock.patch.object(an.news, "_busy", lambda: self.live), mock.patch.object(an, "_told", lambda t: TOLD), mock.patch.object(an.threading, "Thread", thread)):
            p.start()
            self.addCleanup(p.stop)
        self.live = False
        an._tables()
        an.switch(True)
        with an.with_db() as conn:
            conn.execute("DELETE FROM channel_angles")
            conn.commit()

    def post(self, **body):
        r = self.http.post("/api/channel/angles", json=body)
        self.wait()
        return r

    def get(self):
        return self.http.get("/api/channel/angles").get_json()

    def test_what_is_due_is_looked_up_once_and_kept(self):
        self.assertEqual(self.get()["looks"]["GOOD"]["at"], "", "looking at the page's state starts nothing")
        self.post(due=True)
        self.post(due=True)
        self.assertEqual(len(self.asked), 1)
        self.assertIn("how sticky those deposits are", self.asked[0])
        self.assertIn(f"- {LAST}: Goodbank is growing", self.asked[0])
        looks = self.get()["looks"]
        self.assertEqual((looks["GOOD"]["verdict"], looks["GOOD"]["old"], looks["COOL"]["at"], sorted(looks)), ("enough", "", "", ["COOL", "GOOD"]))

    def test_one_to_ease_off_waits_for_his_click(self):
        self.post(ticker="COOL")
        self.assertEqual((self.get()["looks"]["COOL"]["verdict"], len(self.asked)), ("enough", 1))
        self.assertEqual((self.post(ticker="NONE").status_code, self.post().status_code), (404, 400))

    def test_an_answer_gets_old(self):
        self.post(due=True)
        self.now = NOW + dt.timedelta(days=6)
        self.assertEqual(self.get()["looks"]["GOOD"]["old"], "age")
        self.post(due=True)
        self.assertEqual((len(self.asked), self.get()["looks"]["GOOD"]["old"]), (2, ""))
        self.ups = [{"id": "new", "title": "Again", "ticker": "GOOD", "date": self.now.date().isoformat()}]
        self.assertEqual(self.get()["looks"]["GOOD"]["old"], "made")
        self.now += dt.timedelta(days=1)
        self.post(due=True)
        self.assertEqual(len(self.asked), 2, "the move is done, so nothing is looked up for it")

    def test_a_failed_try_says_so_keeps_the_last_answer_and_does_not_hammer(self):
        def away(prompt, claude):
            self.asked.append(prompt)
            raise an.news.Away("no")
        good, self.search = self.search, away
        self.post(due=True)
        self.post(due=True)
        look = self.get()["looks"]["GOOD"]
        self.assertEqual((look["problem"], look["at"], look["looking"], len(self.asked)), (an.news.PLAN_AWAY, "", False, 1))
        self.search = good
        self.post(ticker="GOOD")
        self.search = away
        self.post(ticker="GOOD")
        look = self.get()["looks"]["GOOD"]
        self.assertEqual((look["problem"], look["verdict"]), (an.news.PLAN_AWAY, "enough"))

    def test_nothing_starts_by_itself_during_a_show_or_when_off(self):
        self.live = True
        self.post(due=True)
        self.live = False
        self.assertEqual(self.post(on=False).get_json(), {"ok": True, "on": False, "looks": {}})
        self.post(due=True)
        self.assertEqual(self.asked, [])
        self.assertTrue(self.post(on=True).get_json()["on"])


class Scripts(unittest.TestCase):
    def test_his_own_words_count_when_there_was_no_script(self):
        cc.init_db()
        cut = json.dumps({"units": [{"text": "This is what I said about the bank. " * 60, "keep": True}, {"text": "a slip", "keep": False}]})
        with an.with_db() as conn:
            conn.execute("DELETE FROM producer_projects WHERE ticker = 'TOLDX'")
            conn.execute("INSERT INTO roughcut_jobs (id, video_path, video_filename, analysis_json) VALUES ('rcx','/x','x.mp4',?)", (cut,))
            for pid, text, rc, out in (("tx1", "Written. " * 300, None, "2026-12-01"), ("tx2", "", "rcx", "2026-12-09"), ("tx3", "Not out yet. " * 300, None, "")):
                conn.execute("INSERT INTO producer_projects (id, ticker, title, status, script_text, roughcut_job_id, published_at) VALUES (?,?,?,?,?,?,?)", (pid, "TOLDX", pid, "published" if out else "pitching", text, rc, out))
            conn.commit()
        told = an._told("TOLDX")
        self.assertEqual([(t["title"], t["date"]) for t in told], [("tx2", "2026-12-09"), ("tx1", "2026-12-01")])
        self.assertIn("what I said", told[0]["text"])
        self.assertNotIn("a slip", told[0]["text"])


if __name__ == "__main__":
    unittest.main()
