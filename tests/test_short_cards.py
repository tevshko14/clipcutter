"""Graphics in a Short that say very little: spotting them and writing them again. The AI is a stand-in."""
import copy
import unittest
from unittest.mock import patch

import cc_short_cards as cards
import cc_shorts as sh
import cc_shorts_director as director
import clipcutter as cc

WORDS = [{"word": w, "start": round(4 + i * 0.3, 2), "end": round(4.28 + i * 0.3, 2)} for i, w in enumerate(
    "Nebius has multiple different scenarios to hit guidance, thanks to another big quarter for partnerships, or Microsoft still waiting on 300 megawatts "
    "of capacity that management anticipated. There's a lot of green shoots of how they can get there.".split())]
PAIR = {"id": "b1", "kind": "motion", "template": "short_bars_compare", "start": 4.0, "end": 9.0, "props": {
    "ticker": "NBIS", "title": "Paths to Guidance", "leftTitle": "CATALYST A", "leftValue": "Partnerships", "rightTitle": "CATALYST B", "rightValue": "Microsoft"}}
GOOD = {"id": "b2", "kind": "motion", "template": "short_stat_punch", "start": 9.0, "end": 13.0, "props": {"headline": "They can get there", "statement": "Green Shoots"}}
BETTER = {"title": "Two Ways to Hit Guidance", "leftTitle": "NEBIUS", "leftValue": "New Partnerships", "rightTitle": "MICROSOFT", "rightValue": "Waiting Capacity"}


def card(template, **props):
    return {"id": "x", "kind": "motion", "template": template, "start": 4.0, "end": 9.0, "props": props}


def answer(**row):
    return patch.object(director, "_call_director_llm", return_value=({"beats": [{"id": "b1", **row}]}, "stand-in"))


class Spotting(unittest.TestCase):
    def why(self, template, **props):
        return cards.problem(card(template, **props), WORDS)

    def test_labels_that_name_nothing(self):
        self.assertIn("CATALYST A", cards.problem(PAIR, WORDS))

    def test_values_that_say_nothing(self):
        self.assertIn("High", self.why("short_checklist_save", title="Nebius Guidance", items=[{"label": "Partnerships", "metric": "High"}, {"label": "Capacity", "metric": "Active"}]))
        self.assertIn("POSITIVE", self.why("short_slider_reveal", leftLabel="Microsoft", leftValue="POSITIVE", rightLabel="Guidance", rightValue="NEGATIVE"))

    def test_the_same_word_is_fine_when_he_says_it(self):
        words = [{"word": w, "start": 4 + i * 0.3, "end": 4.2 + i * 0.3} for i, w in enumerate("Baird is bullish on CoreWeave and bearish on Nebius.".split())]
        self.assertEqual(cards.problem(card("short_bars_compare", leftTitle="CoreWeave", leftValue="Bullish", rightTitle="Nebius", rightValue="Bearish"), words), "")

    def test_a_year_is_not_a_number_to_shout(self):
        self.assertIn("only a year", self.why("short_stat_punch", headline="Guidance Target", statNumber=2027, statUnit="Target Year"))

    def test_a_card_about_something_he_never_says(self):
        self.assertIn("isn't what you say", self.why("short_verdict_stamp", stamp="MISPRICED", headline="Ready Infrastructure Wins", bullets=["Scarcity drives rental yields"]))

    def test_a_stock_chart_only_where_he_talks_about_the_price(self):
        self.assertTrue(self.why("short_stock_trace", headline="Capacity"))
        words = [{"word": w, "start": 4 + i * 0.3, "end": 4.2 + i * 0.3} for i, w in enumerate("The stock fell again today.".split())]
        self.assertEqual(cards.problem(card("short_stock_trace", headline="Capacity"), words), "")

    def test_his_own_graphics_and_the_ones_he_kept_are_left_alone(self):
        self.assertEqual(cards.problem({**PAIR, "user_edited": True}, WORDS), "")
        self.assertEqual(cards.weak({"beats": [PAIR, GOOD], "cards_ok": [cards.sign(PAIR)]}, WORDS), {})
        self.assertEqual(list(cards.weak({"beats": [PAIR, GOOD]}, WORDS)), ["b1"])


class Rewriting(unittest.TestCase):
    SPEC = {"beats": [PAIR, GOOD]}

    def rewrite(self, **row):
        with answer(**row) as call:
            out = cards.rewrite("Nebius", "NBIS", copy.deepcopy(self.SPEC), WORDS)
        self.assertEqual(call.call_count, 1)
        self.prompt = call.call_args.args[0]
        return out

    def test_a_better_version_in_his_words(self):
        new = self.rewrite(decision="rewrite", template="short_bars_compare", props=BETTER)["b1"]["new"]
        self.assertEqual(new["props"], {"ticker": "NBIS", **BETTER})
        self.assertEqual((new["start"], new["end"]), (4.0, 9.0))
        self.assertIn("Microsoft still waiting", self.prompt)
        self.assertIn("- They can get there / Green Shoots", self.prompt)

    def test_a_version_that_is_no_better_is_dropped(self):
        for bad in ({"template": "short_bars_compare", "props": PAIR["props"]},
                    {"template": "short_nope", "props": BETTER},
                    {"template": "short_stock_trace", "props": {"headline": "Guidance"}},
                    {"template": "short_stat_punch", "props": {}},
                    {"template": "short_stat_punch", "props": {"headline": "Microsoft capacity", "statNumber": 900, "statUnit": "Megawatts"}},
                    {"template": "short_stat_punch", "props": {"headline": "Nebius has", "statement": "Multiple different scenarios to hit guidance thanks to partnerships"}},
                    {"template": "short_stat_punch", "props": {"headline": "They can get there", "statement": "Green Shoots"}}):
            self.assertEqual(self.rewrite(decision="rewrite", **bad), {}, bad)

    def test_a_number_he_says_is_welcome(self):
        self.assertIn("b1", self.rewrite(decision="rewrite", template="short_stat_punch", props={"headline": "Microsoft waits on", "statNumber": 300, "suffix": " MW", "statUnit": "Of Nebius Capacity"}))

    def test_nothing_weak_means_no_ai_call(self):
        with answer() as call:
            self.assertEqual(cards.rewrite("", "", {"beats": [GOOD]}, WORDS), {})
        call.assert_not_called()

    def test_few_graphics_come_off(self):
        beats = [{**copy.deepcopy(PAIR), "id": f"b{i}", "start": 4.0 + i, "end": 5.0 + i} for i in range(1, 8)]
        with patch.object(director, "_call_director_llm", return_value=({"beats": [{"id": b["id"], "decision": "camera"} for b in beats]}, "x")):
            self.assertEqual(len(cards.rewrite("", "", {"beats": beats}, WORDS)), 1)

    def test_a_new_plan_gets_the_better_version(self):
        beats = copy.deepcopy([PAIR, GOOD])
        with answer(decision="rewrite", template="short_bars_compare", props=BETTER):
            self.assertEqual(cards.improve_plan("", "NBIS", beats, {}, WORDS), [])
        self.assertEqual((beats[0]["props"]["leftValue"], beats[0]["cleaned_from"], beats[1]), ("New Partnerships", PAIR["props"], GOOD))

    def test_a_new_plan_survives_no_answer_and_remembers_what_is_fine(self):
        beats = copy.deepcopy([PAIR, GOOD])
        with patch.object(director, "_call_director_llm", return_value=(None, "")), self.assertLogs("clipcutter", "WARNING"):
            self.assertEqual(cards.improve_plan("", "", beats, {}, WORDS), [])
        with answer(decision="fine"):
            self.assertEqual(cards.improve_plan("", "", beats, {}, WORDS), [cards.sign(PAIR)])
        self.assertEqual(beats, [PAIR, GOOD])
        with answer(decision="camera"):
            cards.improve_plan("", "", beats, {}, WORDS)
        self.assertEqual(beats[0], {"id": "b1", "kind": "camera", "start": 4.0, "end": 9.0})


class InTheApp(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(cc.app.config, {"TESTING": True}))
        self.web = cc.app.test_client()
        job = sh.create_short_job(source_kind="manual", title="Nebius", ticker="NBIS", spec={"beats": copy.deepcopy([PAIR, GOOD]), "words": WORDS, "segments": [{"start": 0.0, "end": 20.0}]})
        self.url = f"/api/shorts/jobs/{job['id']}/graphics"
        self.id = job["id"]
        self.enterContext(patch("cc_short_fix.pictures", return_value={"b1_before": "data:a", "b1_after": "data:b"}))

    def test_it_shows_both_versions_and_changes_nothing(self):
        self.assertEqual(list(self.web.get(self.url + "/weak").get_json()["weak"]), ["b1"])
        with answer(decision="rewrite", template="short_bars_compare", props=BETTER):
            (idea,) = self.web.post(self.url + "/weak").get_json()["ideas"]
        self.assertEqual((idea["id"], idea["pictures"], idea["new"]["props"]["leftValue"]), ("b1", {"before": "data:a", "after": "data:b"}, "New Partnerships"))
        self.assertEqual(sh.get_short_job(self.id)["spec"]["beats"], [PAIR, GOOD])

        self.assertEqual(self.web.post(self.url + "/keep", json={"signs": [idea["sign"]]}).status_code, 200)
        self.assertEqual(self.web.get(self.url + "/weak").get_json()["weak"], {})

    def test_no_answer_is_said_plainly(self):
        with patch.object(director, "_call_director_llm", return_value=(None, "")):
            res = self.web.post(self.url + "/weak")
        self.assertEqual((res.status_code, res.get_json()["error"]), (502, "The AI didn't answer. Try again in a minute."))
        self.assertEqual(self.web.get("/api/shorts/jobs/nope/graphics/weak").status_code, 404)


class HisStay(unittest.TestCase):
    """Planning again or tightening keeps what he changed or took off."""

    def setUp(self):
        words = [{"word": f"word{i}", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(80)]
        plan = [{"kind": "motion", "template": "short_stat_punch", "trigger_phrase": f"word{i} word{i + 1}", "duration_sec": 5, "props": {"statement": f"Plan {i}"}} for i in (10, 22, 34, 46, 58)]
        his = [{"id": "b2", "kind": "motion", "template": "short_stat_punch", "start": 11.0, "end": 16.0, "trigger_phrase": "word22 word23", "props": {"statement": "Mine"}, "user_edited": True},
               {"id": "b4", "kind": "camera", "template": "short_stat_punch", "start": 23.0, "end": 28.0, "trigger_phrase": "word46 word47", "props": {"statement": "Gone"}, "user_edited": True}]
        self.id = sh.create_short_job(source_kind="manual", title="T", spec={"beats": his, "words": words, "segments": [{"start": 0.0, "end": 40.0}]})["id"]
        self.enterContext(patch.object(director, "_load_source_words_and_kept_spans", return_value=(words, [(0.0, 40.0)])))
        self.enterContext(patch.object(director, "_call_director_llm", return_value=({"banner": {"headline": "T"}, "beats": plan}, "x")))

    def check(self):
        beats = sh.get_short_job(self.id)["spec"]["beats"]
        self.assertEqual([b["props"]["statement"] for b in beats if b.get("user_edited")], ["Mine", "Gone"], beats)
        self.assertEqual([b["kind"] for b in beats if b.get("user_edited")], ["motion", "camera"])
        self.assertEqual(len({b["id"] for b in beats}), len(beats))
        for b, after in zip(beats, beats[1:]):
            self.assertLessEqual(b["end"], after["start"])
        return beats

    def test_when_the_ai_edits_it_again_and_when_tightening(self):
        director.direct_short_job(self.id)
        planned = [b["props"]["statement"] for b in self.check() if not b.get("user_edited")]
        self.assertIn("Plan 34", planned)
        self.assertNotIn("Plan 22", planned)
        for tighten in (False, True):
            director.toggle_short_tightening(self.id, tighten)
            self.assertIn("Plan 34", [b["props"]["statement"] for b in self.check()])

    def test_a_new_plan_is_checked_for_weak_graphics(self):
        with patch.object(cards, "improve_plan", return_value=["abc"]) as check:
            director.direct_short_job(self.id)
        check.assert_called_once()
        self.assertEqual(sh.get_short_job(self.id)["spec"]["cards_ok"], ["abc"])
        with patch.object(cards, "improve_plan") as check, patch.object(director, "_call_director_llm", return_value=(None, "")):
            director.direct_short_job(self.id)
        check.assert_not_called()


if __name__ == "__main__":
    unittest.main()
