"""What got clicked is added to the title process. Made without it, everything is exactly as before."""
import datetime as dt
import time
import unittest
from unittest import mock

import cc_thumbnail_studio as ts
import cc_title_lab as tl
import cc_title_names as tn
import cc_title_results as tr

TODAY = dt.date(2026, 12, 25)


def video(i, title, ticker="NBIS", ctr=6.0, imp=100000, ago=None):
    day = TODAY - dt.timedelta(days=10 + i if ago is None else ago)
    return {"id": f"v{i}", "title": title, "date": day.isoformat(), "sec": 600, "views": 9000, "watch": 600.0, "imp": imp, "ctr": ctr, "subs": 5, "rev": 9.0, "type": "Video", "ticker": ticker}


OTHERS = [video(i, f"Some other story {i}", ["SOFI", "MU", "HOOD"][i % 3]) for i in range(12)]
NBIS = [video(20, "I bought more", ctr=9.0), video(21, "This could break it", ctr=7.8), video(22, "New price target", ctr=4.2), video(23, "Only fans saw this", ctr=20.0, imp=20000)]


class Results(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(tr.numbers, "taken", return_value=TODAY)
        p.start()
        self.addCleanup(p.stop)

    def titles(self, d, side):
        return [r["title"] for r in d[side]]

    def test_its_own_titles_by_clicks_next_to_usual(self):
        d = tr.clicked(OTHERS + NBIS, "nbis", TODAY)
        self.assertEqual((d["own"], d["borrowed"], d["n"], self.titles(d, "better"), self.titles(d, "worse")), (True, False, 3, ["I bought more", "This could break it"], ["New price target"]))
        self.assertAlmostEqual(d["better"][0]["times"], 1.5)

    def test_the_channel_stands_in_where_a_stock_has_too_little(self):
        few = tr.clicked(OTHERS + NBIS, "RKLB", TODAY)
        self.assertEqual((few["own"], few["borrowed"], self.titles(few, "better")), (False, True, ["I bought more", "This could break it"]))
        weak = tr.clicked(OTHERS + NBIS + [video(30, "Micron fell", "MU", ctr=3.0)], "MU", TODAY)
        self.assertEqual((weak["own"], weak["borrowed"], self.titles(weak, "better"), self.titles(weak, "worse")), (True, True, ["I bought more", "This could break it"], ["Micron fell"]))
        self.assertIn("on the whole channel:\n  - \"I bought more\"", tr.ask(weak, 5))
        self.assertIn("less than usual, about MU:", tr.ask(weak, 5))

    def test_nothing_to_learn_from_asks_for_nothing(self):
        self.assertEqual(tr.ask(tr.clicked([], "NBIS", TODAY), 5), "")
        self.assertEqual(tr.ask(tr.clicked(OTHERS, "MU", TODAY), 5), "")

    def test_how_a_pick_did(self):
        up = NBIS + OTHERS + [video(40, "Could Nebius lose its place?!", ago=2)]
        race = lambda i, title, ago: {"id": i, "winner_title": title, "created_at": f"{TODAY - dt.timedelta(days=ago)} 15:00:00"}
        got = tr.picked([race("a", "I BOUGHT more...", 31), race("b", "Could Nebius LOSE its place", 2), race("c", "I bought more", 90), race("d", "", 31), race("e", "Something never made", 31)], up, TODAY)
        self.assertEqual({k: (v["id"], v["times"] and round(v["times"], 2)) for k, v in got.items()}, {"a": ("v20", 1.5), "b": ("v40", None)})


class Thumbnails(unittest.TestCase):
    """Ideas for thumbnails: his results instead of the fixed numbers, one question at most. Switched off, everything is as before."""

    KEYS = {"gemini": "x", "anthropic": "x", "openai": "x"}
    CALLS = {"gemini": "_call_gemini_json", "claude": "_call_anthropic_api_json", "openai": "_call_openai_api_json"}

    def race(self, results, first="PRICED IN?", second="NOT GOOD"):
        asked = {}

        def call(who):
            def answer(prompt, *_):
                asked[who] = prompt
                return {"recommendation_reason": "The question wins.", "concepts": [{"overlay_line1": t, "why_click": f"About {t}"} for t in (first, second)]}, "m"
            return answer
        with mock.patch.object(tl, "_get_provider_keys", return_value=self.KEYS), mock.patch.multiple(tl, **{f: call(who) for who, f in self.CALLS.items()}):
            r = ts.start_concept_race(title="Nebius fell", ticker="NBIS", auto_render_top_picks=False, results=results)
            for _ in range(200):
                got = ts.get_concept_race(r["id"])
                if got["status"] != "running":
                    break
                time.sleep(0.02)
        self.assertEqual((got["status"], len(asked)), ("done", 3))
        return asked, {who: [c["overlay_line1"] for c in b["concepts"]] for who, b in got["concepts"].items()}, got["concepts"]

    def facts(self):
        with mock.patch.object(tr.numbers, "taken", return_value=TODAY):
            return tr.thumbs(tr.clicked(OTHERS + NBIS, "NBIS", TODAY)), tr.thumbs(tr.clicked([], "NBIS", TODAY))

    def test_what_they_hear(self):
        facts, none = self.facts()
        self.assertEqual(none, "")
        self.assertIn('His usual click rate now is 6.0%', facts)
        self.assertIn('more than usual, about NBIS:\n  * 1.50x (9.0%) "I bought more"', facts)
        self.assertIn('less than usual, about NBIS:\n  * 0.70x (4.2%) "New price target"', facts)
        self.assertNotIn("Only fans saw this", facts)

    def test_with_his_results(self):
        facts, _ = self.facts()
        asked, order, full = self.race(facts)
        for who, p in asked.items():
            self.assertIn(facts, p)
            self.assertNotIn("Proven High-CTR Drivers", p)
            self.assertEqual("statements in ALL your concepts" in p, who != "claude")
            self.assertEqual("at most ONE of your concepts" in p, who == "claude")
        self.assertEqual(order, {"claude": ["PRICED IN?", "NOT GOOD"], "gemini": ["NOT GOOD", "PRICED IN?"], "openai": ["NOT GOOD", "PRICED IN?"]})
        self.assertEqual((full["gemini"]["recommendation_reason"], [c["is_recommended"] for c in full["gemini"]["concepts"]]), ("About NOT GOOD", [True, False]))
        self.assertEqual(full["claude"]["recommendation_reason"], "The question wins.")

    def test_two_questions_stay_as_they_are(self):
        self.assertEqual(self.race(self.facts()[0], second="WORTH IT?")[1]["gemini"], ["PRICED IN?", "WORTH IT?"])

    def test_switched_off_nothing_changes(self):
        asked, order, full = self.race("")
        for who, p in asked.items():
            self.assertIn("Proven High-CTR Drivers", p)
            self.assertNotIn("LAST RULE", p)
            self.assertTrue(p.endswith("}}") or p.endswith("}"))
            self.assertEqual(order[who], ["PRICED IN?", "NOT GOOD"])
        self.assertIn("Pick 1 = 'binary_question' (2-word gut verdict", asked["claude"])

    def test_the_switch(self):
        import clipcutter as app
        with mock.patch.object(app.numbers, "videos", return_value=OTHERS + NBIS), mock.patch.object(app.title_results.numbers, "taken", return_value=TODAY), \
                mock.patch.object(app.news, "now_et", return_value=dt.datetime(2026, 12, 25, 12)):
            self.assertIn("I bought more", app._thumb_results({"from_results": True, "ticker": "NBIS"}))
            self.assertEqual(app._thumb_results({"ticker": "NBIS"}), "")
        with mock.patch.object(app.numbers, "videos", side_effect=OSError("gone")):
            self.assertEqual(app._thumb_results({"from_results": True, "ticker": "NBIS"}), "")


class Process(unittest.TestCase):
    """His process comes first: nothing of it may change."""

    ASK = dict(topic="Nebius funding", ticker="NBIS", contenders=["claude"], hook_excerpt="A hook. " * 20)

    def test_the_ais_get_the_same_as_before_and_then_the_extra(self):
        before = tl.prepare_title_race(**self.ASK)["prompt"]
        after = tl.prepare_title_race(**self.ASK, extra="\n\nONE EXTRA")["prompt"]
        self.assertEqual(before, tl.build_title_race_prompt(topic="Nebius funding", ticker="NBIS", hook_excerpt=self.ASK["hook_excerpt"], count=5, philosophy_id=tl._resolve_title_philosophy("")["id"]))
        self.assertEqual(after, before + "\n\nONE EXTRA")

    def test_the_extra_title_never_takes_the_place_of_the_ais_own(self):
        own = [{"title": "Nebius Investors Are WRONG...", "recommended": True}, {"title": "HOW Nebius Funds $45B (Watch THIS)", "recommended": False}]
        extra = {"title": "I Just Bought MORE Nebius...", "recommended": True, "from_results": True}
        tier = tl.classify_ticker_strategy("NBIS")
        alone, both = tl._normalize_contender_titles(own, "NBIS", tier, "claude"), tl._normalize_contender_titles([extra, *own], "NBIS", tier, "claude")
        self.assertEqual(both[:-1], alone)
        self.assertEqual((both[-1]["title"], both[-1]["from_results"], both[-1]["recommended"]), (extra["title"], True, False))
        with mock.patch.object(tl, "_get_provider_keys", return_value={"claude": "k", "gemini": "", "openai": ""}), \
                mock.patch.object(tl, "_call_anthropic_api_json", side_effect=lambda *a: ({"titles": [dict(t) for t in self.sent]}, "Claude")):
            self.sent = own
            a = tl._run_single_contender("claude", "p", "NBIS", tier, {})
            self.sent = [*own, extra]
            b = tl._run_single_contender("claude", "p", "NBIS", tier, {})
        self.assertEqual([a[k] for k in ("recommended_title", "top_score", "avg_score")], [b[k] for k in ("recommended_title", "top_score", "avg_score")])

    def test_combining_works_with_the_ais_own_titles(self):
        lane = {"status": "ok", "name": "Claude", "titles": [{"title": "Made by the playbook"}, {"title": "Made from results", "from_results": True}]}
        with mock.patch.object(tl, "_get_provider_keys", return_value={"gemini": "k", "claude": "", "openai": ""}), mock.patch.object(tl, "_call_gemini_json", return_value=({"winners": []}, "G")) as ask:
            tl.synthesize_best_hybrid_titles("t", "NBIS", [lane])
        self.assertIn("Made by the playbook", ask.call_args.args[0])
        self.assertNotIn("Made from results", ask.call_args.args[0])


class CompanyName(unittest.TestCase):
    """At least one title says Nebius, not only NBIS. Without it, everything is as before."""

    NBIS = {"ticker": "NBIS", "name": "Nebius", "strict": False}

    def setUp(self):
        p = mock.patch.object(tn.cc_plans, "known_name", lambda t: {"SOFI": "SoFi", "AEHR": "Aehr Test", "QBTS": "D-Wave"}.get(t, ""))
        p.start()
        self.addCleanup(p.stop)
        import clipcutter as app
        p = mock.patch.dict(app.app.config, TESTING=True)
        p.start()
        self.addCleanup(p.stop)
        self.tier = tl.classify_ticker_strategy("NBIS")

    def named(self, titles, company=NBIS):
        return tl._normalize_contender_titles(titles, "NBIS", self.tier, "claude", company)

    def test_only_where_the_ticker_is_not_the_name(self):
        self.assertEqual(tn.company("nbis"), self.NBIS)
        self.assertEqual([(tn.company(t) or {}).get("name") for t in ("SOFI", "AEHR", "QBTS", "XYZ", "", "MACRO NEWS", "5 STOCKS", "BMNR")], [None, None, "D-Wave", None, None, None, None, "BitMine"])

    def test_words_that_look_like_a_ticker(self):
        now = tn.company("NOW")
        self.assertEqual([tn.only_ticker(t, now) for t in ("What I'm BUYING NOW", "Is it over? (NOW)", "$NOW fell", "ServiceNow (NOW) fell")], [False, True, True, False])
        self.assertEqual(tn.swapped("Sell NOW? (NOW)", now), "Sell NOW? (ServiceNow)")
        self.assertEqual([tn.swapped(t, self.NBIS) for t in ("Why $NBIS FELL", "NEBIUS (NBIS) fell", "NBIS " + "x" * 95)], ["Why Nebius FELL", "", ""])

    def test_the_ai_adds_one(self):
        own = [{"title": "NBIS Just CRASHED...", "recommended": True}, {"title": "This Is Getting SCARY"}]
        got = self.named([*own, {"title": "Nebius Just CRASHED...", "from_name": True, "recommended": True, "why_tevis": "Based on the first."}])
        self.assertEqual(got[:-1], self.named(own, None))
        self.assertEqual((got[-1]["title"], got[-1]["from_name"], got[-1]["recommended"], got[-1]["why_tevis"]), ("Nebius Just CRASHED...", True, False, "Based on the first."))
        self.assertEqual(tl._by_the_playbook(got), got[:-1])

    def test_when_it_forgets_its_best_one_gets_the_name(self):
        own = [{"title": "This Is Getting SCARY"}, {"title": "NBIS Just CRASHED...", "recommended": True}]
        for sent in (own, [*own, {"title": "Still only NBIS here", "from_name": True}]):
            last = self.named(sent)[-1]
            self.assertEqual((last["title"], last["from_name"], last["recommended"], last["char_len"]), ("Nebius Just CRASHED...", True, False, 22))
            self.assertNotIn("swapped", last)

    def test_nothing_is_added_when_one_has_it(self):
        self.assertEqual([t["title"] for t in self.named([{"title": "NEBIUS Is Back?!", "recommended": True}, {"title": "Nebius again", "from_name": True}])], ["NEBIUS Is Back?!"])
        both = self.named([{"title": "NBIS fell", "recommended": True}, {"title": "I bought MORE Nebius", "from_results": True}])
        self.assertEqual([bool(t.get("from_name")) for t in both], [False, False])
        self.assertEqual([t["title"] for t in self.named([{"title": "No stock in here"}])], ["No stock in here"])

    def test_all_marked_by_mistake_are_its_own(self):
        got = self.named([{"title": "Nebius one", "from_name": True}, {"title": "NBIS two", "from_name": True}])
        self.assertEqual((len(got), sum(bool(t["recommended"]) for t in got)), (2, 1))

    def test_switched_off_the_mark_means_nothing(self):
        got = self.named([{"title": "NBIS fell", "recommended": True}, {"title": "Nebius fell", "from_name": True}], None)
        self.assertEqual((len(got), [t for t in got if t.get("from_name")]), (2, []))

    def test_what_the_ais_get(self):
        import clipcutter as app
        c = app.app.test_client()
        ask = lambda **b: c.post("/api/title-lab/preview-prompt", json={"topic": "Funding", "ticker": "NBIS", **b}).get_json()["prompt"]
        with mock.patch.object(app.numbers, "videos", return_value=[]):
            off, on = ask(), ask(company_name=True)
            self.assertEqual((on, off), (off + tn.ask(self.NBIS), ask(company_name=False)))
            self.assertEqual(c.get("/api/title-lab/company?ticker=NBIS").get_json()["company"], self.NBIS)
            self.assertIsNone(c.get("/api/title-lab/company?ticker=SOFI").get_json()["company"])
            sofi = {"ticker": "SOFI"}
            self.assertEqual(ask(**sofi, company_name=True), ask(**sofi))

    def test_a_race_and_a_pasted_reply(self):
        import clipcutter as app
        c = app.app.test_client()
        reply = {"titles": [{"title": "NBIS Just CRASHED...", "recommended": True}]}
        with mock.patch.object(app.numbers, "videos", return_value=[]), mock.patch.object(tl, "_get_provider_keys", return_value={"claude": "k", "gemini": "", "openai": ""}), \
                mock.patch.object(tl, "_call_anthropic_api_json", side_effect=lambda *a: (reply, "Claude")):
            for on, want in ((True, ["NBIS Just CRASHED...", "Nebius Just CRASHED..."]), (False, ["NBIS Just CRASHED..."])):
                d = c.post("/api/title-lab/race", json={"topic": "Funding", "ticker": "NBIS", "contenders": ["claude"], "sync": True, "company_name": on}).get_json()
                lane = d["race"]["contenders"][0]
                self.assertEqual(([t["title"] for t in lane["titles"]], lane["recommended_title"]["title"], "company" in d["race"]), (want, want[0], on))
                p = c.post("/api/title-lab/paste", json={"race_id": d["race_id"], "contender_id": "openai", "ticker": "NBIS", "raw_text": "1. NBIS Just Changed EVERYTHING"}).get_json()
                self.assertEqual(len(p["contender"]["titles"]), len(want))

    def test_combining_leaves_it_out(self):
        lane = {"status": "ok", "name": "Claude", "titles": [{"title": "Its own"}, {"title": "The Nebius one", "from_name": True}]}
        with mock.patch.object(tl, "_get_provider_keys", return_value={"gemini": "k", "claude": "", "openai": ""}), mock.patch.object(tl, "_call_gemini_json", return_value=({"winners": []}, "G")) as ask:
            tl.synthesize_best_hybrid_titles("t", "NBIS", [lane])
        self.assertNotIn("The Nebius one", ask.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
