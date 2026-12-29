"""Tickers, quarters and wording on graphics: what is put right by itself, what only gets a note, and what is left alone."""
import json
import re
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import cc_labels as lab
import cc_motion as mot

SCRIPT = "Corvane Power Systems, trading under the ticker CPSX, grew its backlog."
COMPANIES = {"CPSX": "Corvane Power Systems, Inc.", "TSLA": "Tesla, Inc.", "WXYZ": "Wexford Yards Inc."}


def look(ticker):
    return COMPANIES.get(ticker, "")


def said(*lines):
    return [{"start": i * 10.0, "end": i * 10.0 + 9, "text": t, "keep": True} for i, t in enumerate(lines)]


def card(ticker="", template="lower_third_stat", at=1, **props):
    return {"id": f"c{at}", "template": template, "label": f"{ticker} card", "enabled": True, "status": "rendered", "start_sec": at, "end_sec": at + 5,
            "props": {**({"ticker": ticker} if ticker else {}), **props}}


def notes(cue, units, script=""):
    lab.review([cue], units, script)
    return cue.get("label_notes") or []


class Tickers(unittest.TestCase):
    HEARD = said("Corvane had a great quarter.", "Corvane is still growing.")

    def fix(self, cues, units=None, script=SCRIPT, **kw):
        return lab.fix(cues, self.HEARD if units is None else units, script, look=look, **kw)

    def test_an_invented_ticker_becomes_the_one_in_his_script(self):
        cues = [card("CPSX", at=1), card("CORV", at=10, headline="CORV Backlog"), card("CPSX", at=20)]
        self.assertEqual(self.fix(cues), 1)
        self.assertEqual((cues[1]["props"], cues[1]["label"], cues[1]["status"]), ({"ticker": "CPSX", "headline": "CPSX Backlog"}, "CPSX card", "planned"))
        self.assertEqual((cues[1]["label_fixed"]["was"], cues[1]["label_fixed"]["now"]), ("CORV", "CPSX"))
        self.assertEqual(cues[0]["status"], "rendered", "the right ones aren't made again")

    def test_also_when_every_graphic_has_it_wrong(self):
        cues = [card("CORV", at=n, headline="CORV Sales") for n in (1, 10, 20)]
        self.assertEqual(self.fix(cues), 3)
        self.assertEqual({c["props"]["ticker"] for c in cues}, {"CPSX"})

    def test_his_word_stands(self):
        cue = card("CORV")
        self.fix([cue])
        self.assertTrue(lab.put_back(cue))
        self.assertEqual((cue["props"], cue["label"]), ({"ticker": "CORV"}, "CORV card"))
        self.assertEqual(self.fix([cue]), 0, "what he put back isn't changed again")
        self.assertFalse(lab.put_back(cue))
        for key in ("user_edited", "user_custom"):
            self.assertEqual(self.fix([{**card("CORV"), key: True}]), 0)

    def test_a_real_company_he_never_names_only_gets_a_note(self):
        cue = card("WXYZ")
        self.assertEqual(self.fix([cue]), 0)
        self.assertEqual(notes(cue, self.HEARD, SCRIPT), ["The ticker is WXYZ (Wexford Yards Inc.), and you don't name it in this video."])
        lab.fine(cue)
        self.assertEqual(self.fix([cue]), 0)
        self.assertEqual(notes(cue, self.HEARD, SCRIPT), [])

    def test_a_ticker_that_doesnt_exist_and_isnt_his_company_gets_a_note(self):
        cue = card("ZZQK")
        self.assertEqual(self.fix([cue]), 0)
        self.assertEqual(notes(cue, self.HEARD, SCRIPT), ["There is no stock with the ticker ZZQK."])

    def test_saying_the_company_is_enough_and_topics_are_not_tickers(self):
        cues = [card("NVDA", at=1), card("SPY", at=2), card("CYBER", at=3), card("WXYZ", at=4), card("BTC-USD", at=5)]
        units = said("Nvidia sells to everyone.", "Wexford is a customer.")
        self.assertEqual(self.fix(cues, units), 0)
        self.assertEqual([notes(c, units, SCRIPT) for c in cues], [[]] * 5)

    def test_no_internet_means_no_opinion(self):
        cue = card("CORV")
        with mock.patch.object(lab, "_ask_yahoo", side_effect=OSError("offline")):
            self.assertEqual(lab.fix([cue], self.HEARD, SCRIPT), 0)
        self.assertEqual(cue["props"], {"ticker": "CORV"})
        self.assertEqual(notes(cue, self.HEARD, SCRIPT), [])

    def test_only_a_missing_page_means_there_is_no_such_stock(self):
        for code, want in ((404, ""), (429, None)):
            lab._ask_yahoo.cache_clear()
            with mock.patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError("u", code, "", {}, None)):
                self.assertEqual(lab.listed("CORV"), want)
        lab._ask_yahoo.cache_clear()

    def test_a_graphic_about_the_other_company(self):
        units = said(*["SpaceX will be worth more."] * 6, "Tesla fell.")
        ours, theirs, both = card("TSLA", at=2, headline="SpaceX Plan"), card("TSLA", at=61, headline="Tesla Fell"), card("TSLA", at=2, headline="SpaceX and Tesla")
        self.assertEqual(self.fix([ours, theirs, both], units, ""), 1)
        self.assertEqual([c["props"]["ticker"] for c in (ours, theirs, both)], ["SPCX", "TSLA", "TSLA"])
        self.assertIn("SpaceX, which is SPCX", ours["label_fixed"]["text"])

    def test_a_price_chart_gets_the_right_prices_or_stays(self):
        found = {"pricePoints": [1, 2, 3], "companyName": "Corvane Power Systems", "latestPrice": 3.0}
        for history, want in ((found, "CPSX"), (None, "CORV")):
            cue = card("CORV", "stock_price_trace", timeframe="1Y")
            with mock.patch.object(mot, "fetch_ticker_history", return_value=history):
                self.fix([cue])
            self.assertEqual((cue["props"]["ticker"], cue["props"].get("pricePoints")), (want, history and [1, 2, 3]))
            self.assertEqual(bool(notes(cue, self.HEARD, SCRIPT)), not history)
            if history:
                lab.put_back(cue)
                self.assertEqual(cue["props"], {"ticker": "CORV", "timeframe": "1Y"})

    def test_a_ticker_nobody_sees_is_put_right_quietly(self):
        hidden = lambda **kw: {**card("CORV", at=2), "look": "clean", **kw}
        new, made, titled = hidden(status="planned"), hidden(), hidden(props={"ticker": "CORV", "headline": "CORV Sales"})
        self.assertEqual(self.fix([new, made, titled]), 2)
        self.assertEqual((new["props"]["ticker"], new.get("label_fixed")), ("CPSX", None))
        self.assertEqual((made["props"]["ticker"], made["status"]), ("CORV", "rendered"), "making it again would change nothing")
        self.assertEqual((titled["props"]["headline"], titled["label_fixed"]["was"]), ("CPSX Sales", "CORV"))
        other = {**card("WXYZ"), "look": "clean"}
        self.fix([other])
        self.assertEqual(notes(other, self.HEARD, SCRIPT), [])
        other["template"] = "earnings_scorecard"
        self.assertEqual(len(notes(other, self.HEARD, SCRIPT)), 1)

    def test_which_designs_show_the_ticker(self):
        src = Path(mot.__file__).parent / "motion_engine" / "src"
        draws = set()
        for f in src.glob("Clean*.tsx"):
            parts = re.split(r"^export (?:const|function) (\w+)", f.read_text(encoding="utf-8"), flags=re.M)
            draws |= {name for name, body in zip(parts[1::2], parts[2::2]) if re.search(r"\bp\.ticker\b|\bpriceFacts\(", body)}
        designs = dict(re.findall(r"^  (\w+): (Clean\w+),", (src / "cleanDesigns.tsx").read_text(encoding="utf-8"), flags=re.M))
        self.assertGreater(len(designs), 30)
        self.assertEqual({t for t, name in designs.items() if name in draws}, lab.SHOWN)

    def test_one_graphic_at_a_time(self):
        cues = [card("CORV", at=1), card("CORV", at=10)]
        self.assertEqual(self.fix(cues, only={"c10"}), 1)
        self.assertEqual([c["props"]["ticker"] for c in cues], ["CORV", "CPSX"])

    def test_the_switch_turns_all_of_it_off(self):
        cue = card("CORV", headline="AI compute compute")
        with mock.patch.object(lab, "load_config", return_value={"check_labels": False}):
            self.assertEqual(self.fix([cue]), 0)
            self.assertEqual(notes({**cue, "ticker_note": {"for": "CORV", "text": "x"}}, self.HEARD, SCRIPT), [])
        self.assertEqual(cue["props"], {"ticker": "CORV", "headline": "AI compute compute"})


class Quarters(unittest.TestCase):
    UNITS = said("In the fiscal second quarter revenue was up.", "Next they guide.")

    def test_a_quarter_he_never_names(self):
        self.assertEqual(notes(card(title="Q3 FY26 Results", sub="Q3 Revenue"), self.UNITS), ["It says Q3 FY26, and you never name that quarter. You say Q2."])

    def test_the_ways_he_says_it(self):
        self.assertEqual(lab.quarters_in("Q1, fiscal second-quarter, the 3rd quarter and the December quarter"), {1, 2, 3, 4})
        for text in ("Q2 FY27 Results", "Q2\u2013Q4 average", "Fiscal 2027"):
            self.assertEqual(notes(card(title=text), self.UNITS), [], text)

    def test_a_date_on_a_timeline_is_left_alone(self):
        self.assertEqual(notes(card(title="Q1 2027 launch"), said("It launches early next year.")), [])


class Wording(unittest.TestCase):
    UNITS = said("The compute rally shows concentration in EBITDA.")

    def test_a_word_twice_is_fixed(self):
        cue = card(headline="High-density AI compute compute")
        self.assertEqual(lab.fix([cue], self.UNITS, look=look), 1)
        self.assertEqual(cue["props"]["headline"], "High-density AI compute")
        self.assertIn("compute", cue["word_fixed"])
        quote = card(template="exec_quote_card", quote="It is very very good, really really")
        self.assertEqual(lab.fix([quote], self.UNITS, look=look), 0, "someone else's words stay as they are")

    def test_slips(self):
        for text, want in (("CONCENTATION RISK", "typo of \u201cCONCENTRATION\u201d"), ("23% DECT MARGIN", "\u201cDECT\u201d isn't a word"), ("Needs $1.5H2 revenue", "$1.5H2")):
            found = notes(card(headline=text), self.UNITS)
            self.assertEqual(len(found), 1, text)
            self.assertIn(want, found[0])

    def test_ordinary_market_words_are_left_alone(self):
        for text in ("Hypergrowth ROIC and ARPU", "Chipmakers rally", "DEC vs SEP", "$1.5B in H2", "EBITDA Comps", "LatAm Headcount"):
            self.assertEqual(notes(card(headline=text), self.UNITS), [], text)

    def test_its_fine_covers_that_note_only(self):
        cue = card(headline="23% DECT MARGIN")
        notes(cue, self.UNITS)
        lab.fine(cue)
        self.assertEqual(notes(cue, self.UNITS), [])
        cue["props"]["headline"] = "CONCENTATION"
        self.assertEqual(len(notes(cue, self.UNITS)), 1)


class OneClick(unittest.TestCase):
    UNITS = said("The compute rally shows concentration in EBITDA.")

    def test_a_typo_is_changed_everywhere_on_the_graphic(self):
        cue = card(headline="CONCENTATION RISK", metrics=[{"label": "Concentation", "value": "$22.3B"}], imagePath="/a/concentation.png")
        cue["label"] = "Concentation risk"
        self.assertEqual(len(notes(cue, self.UNITS)), 2)
        self.assertEqual([(f["was"], f["now"]) for f in cue["label_fixes"]], [("CONCENTATION", "CONCENTRATION"), ("Concentation", "Concentration")])
        self.assertTrue(lab.mend(cue))
        self.assertEqual(cue["props"], {"headline": "CONCENTRATION RISK", "metrics": [{"label": "Concentration", "value": "$22.3B"}], "imagePath": "/a/concentation.png"})
        self.assertEqual((cue["label"], cue["status"]), ("Concentration risk", "planned"))
        self.assertEqual(notes(cue, self.UNITS), [])
        self.assertFalse(lab.mend(cue), "there is nothing left to change")

    def test_a_note_without_an_answer_has_no_button_and_stays(self):
        cue = card(headline="CONCENTATION", sub="23% DECT MARGIN")
        self.assertEqual((len(notes(cue, self.UNITS)), len(cue["label_fixes"])), (2, 1))
        lab.mend(cue)
        self.assertEqual(notes(cue, self.UNITS), ["\u201cDECT\u201d isn't a word."])
        self.assertNotIn("label_fixes", cue)
        self.assertFalse(lab.mend(cue))

    def test_a_known_ticker_and_putting_it_back_keeps_the_spelling(self):
        cue = card("TSLA", "stock_price_trace", headline="TSLA CONCENTATION", pricePoints=[1, 2])
        cue["ticker_note"] = {"for": "TSLA", "to": "SPCX", "text": "The ticker says TSLA. This one is about SpaceX, which is SPCX."}
        self.assertEqual(len(notes(cue, self.UNITS)), 2)
        with mock.patch.object(mot, "fetch_ticker_history", return_value=None):
            self.assertFalse(lab.mend(json.loads(json.dumps(cue))), "never the new name over the old prices")
        with mock.patch.object(mot, "fetch_ticker_history", return_value={"pricePoints": [5, 6]}), mock.patch.object(mot, "fetch_ticker_logo", return_value=""):
            self.assertTrue(lab.mend(cue))
        self.assertEqual((cue["props"]["headline"], cue["props"]["pricePoints"]), ("SPCX CONCENTRATION", [5, 6]))
        self.assertTrue(lab.put_back(cue))
        self.assertEqual((cue["props"]["headline"], cue["props"]["pricePoints"]), ("TSLA CONCENTRATION", [1, 2]))


class InTheApp(unittest.TestCase):
    def test_the_ai_is_told_the_ticker(self):
        prompt = mot.build_director_prompt(said("Corvane grew a lot this year and I like it."), script_text=SCRIPT)
        self.assertIn("this ticker: CPSX", prompt)
        self.assertIn("Never work out a ticker", mot.build_director_prompt(said("Corvane grew a lot this year.")))

    def test_a_pasted_plan_is_put_right_before_the_price_chart_is_added(self):
        plan = json.dumps([{"template": "lower_third_stat", "label": "CORV", "start_sec": 21, "end_sec": 27, "props": {"ticker": "CORV", "headline": "Backlog"}}])
        units = said(*["Corvane grew a lot this year and I still like the company."] * 8)
        with mock.patch.object(lab.fix, "__defaults__", ("", None, look)), mock.patch.object(mot, "fetch_ticker_history", return_value=None), mock.patch.object(mot, "fetch_ticker_logo", return_value=""):
            cues = mot.parse_pasted_cue_plan(plan, units, script_text=SCRIPT)
        self.assertEqual({c["props"]["ticker"] for c in cues if c["props"].get("ticker")}, {"CPSX"})

    def test_a_chart_frame_is_named_after_the_company_in_the_sentence(self):
        units = said("Tesla is great.", "Tesla again.", "SpaceX free cash flow and operating margin are both going to improve.")
        slots = mot.suggest_optional_wrapper_slots(units, [card("TSLA", at=1)])
        self.assertEqual([s["props"]["ticker"] for s in slots], ["SPCX"])

    def test_a_note_never_means_making_it_again(self):
        cue = card("CPSX")
        h = mot._cue_hash(cue)
        self.assertEqual(mot._cue_hash({**cue, "label_notes": ["x"], "labels_ok": ["x"], "ticker_note": {"for": "CPSX", "text": "x"}, "label_fixes": [{}], "words_fixed": [{}]}), h)

    def test_the_buttons(self):
        import clipcutter as cc

        jid, cues = "rc_labels_test", [card("CORV", at=1), card(at=11, headline="23% DECT MARGIN")]
        lab.fix(cues, Tickers.HEARD, SCRIPT, look=look)
        with cc.with_db() as conn:
            conn.execute("INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, motion_json, script_text) VALUES (?, 'ready', '/tmp/x.mp4', ?, ?, ?)",
                         (jid, json.dumps({"units": Tickers.HEARD}), json.dumps({"cues": cues}), SCRIPT))
            conn.commit()
        self.addCleanup(self.drop, cc, jid)
        with mock.patch.dict(cc.app.config, TESTING=True):
            put = lambda **d: cc.app.test_client().put(f"/api/roughcut/jobs/{jid}/motion", json=d)
            seen = {c["id"]: c for c in put(cue_id="c1", label_fixed=False).get_json()["motion"]["cues"]}
            self.assertEqual(seen["c1"]["props"]["ticker"], "CORV")
            self.assertNotIn("label_notes", seen["c1"], "he put it back, so there's nothing to bring up")
            self.assertEqual(len(seen["c11"]["label_notes"]), 1)
            self.assertEqual(put(cue_id="c1", label_fixed=False).status_code, 400)
            seen = {c["id"]: c for c in put(cue_id="c11", labels_ok=True).get_json()["motion"]["cues"]}
            self.assertNotIn("label_notes", seen["c11"])
            self.assertEqual(put(cue_id="c11", fix_labels=True).status_code, 400)
            seen = put(cue_id="c11", props={"headline": "STILL GROWNIG"}).get_json()["motion"]["cues"][1]
            self.assertEqual(seen["label_fixes"], [{"was": "GROWNIG", "now": "GROWING"}])
            seen = put(cue_id="c11", fix_labels=True).get_json()["motion"]["cues"][1]
            self.assertEqual((seen["props"]["headline"], seen["words_fixed"]), ("STILL GROWING", [{"was": "GROWNIG", "now": "GROWING"}]))
            self.assertNotIn("label_notes", seen)

    @staticmethod
    def drop(cc, jid):
        with cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
            conn.commit()


if __name__ == "__main__":
    unittest.main()
