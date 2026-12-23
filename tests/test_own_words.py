"""Held graphics that can be settled without asking: his own words on a quote, and sums of numbers he said."""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cc_factlock as fl
import cc_motion as mot
import cc_own_words as ow

SCRIPT = ("BitMine now owns just over 6.1M ETH.\n\n"
          "Because the shares are perpetual, there's no maturity date when those payments end. "
          "They have to keep paying.\n\n"
          "AI / Crypto | Recording script v1.2\n\n3\n")
UNITS = [{"id": "u1", "start": 0.0, "end": 9.0, "keep": True,
          "text": "And because the shares are perpetual, there's no maturity date when those payments could end. They have to keep paying."}]


def quote(before="Shares are perpetual with no maturity date,", high="and skipped payments accumulate.", source="BitMine Prospectus", **extra):
    return {"id": "q1", "template": "quote_highlight", "start_sec": 1.0, "end_sec": 6.0, "enabled": True, "status": "ready",
            "rendered_path": "/old.mov", "render_hash": "x",
            "props": {"pill": "SEC FILING", "source": source, "beforeText": before, "highlightText": high, "afterText": ""}, **extra}


def graphic(template, props, spoken, script=""):
    cue = {"template": template, "start_sec": 0, "end_sec": 5, "props": props}
    return fl.check_cue(cue, fl.Evidence([{"start": 0.0, "end": 9.0, "text": spoken}], script))


def compare(left, right, delta, spoken, left_sub="", right_sub=""):
    return graphic("metric_compare", {"title": "", "leftTitle": "Before", "leftValue": left, "leftSub": left_sub,
                                      "rightTitle": "Now", "rightValue": right, "rightSub": right_sub or delta}, spoken)


class HisOwnWords(unittest.TestCase):
    def test_a_made_up_quote_becomes_his_sentence_credited_to_him(self):
        cue = quote()
        self.assertTrue(ow.fix(cue, UNITS, SCRIPT))
        p = cue["props"]
        text = " ".join(f"{p['beforeText']} {p['highlightText']} {p['afterText']}".split())
        self.assertEqual(text, "Because the shares are perpetual, there's no maturity date when those payments end.")
        self.assertEqual((p["source"], p["pill"]), ("Fundamentals of Investing", "KEY POINT"))
        self.assertEqual((cue["status"], cue["rendered_path"], cue["render_hash"]), ("planned", "", ""))
        self.assertEqual(cue["own_words"]["credited"], "BitMine Prospectus")
        self.assertEqual(fl.check_cue(cue, fl.Evidence(UNITS, SCRIPT))["verdict"], "verified")

    def test_a_reworded_quote_gets_its_exact_words_back_and_keeps_its_credit(self):
        script = "Listen to what Nebius said.\n\n“We have secured all the power and components we plan to bring online in 2027.”\n"
        said = [{"start": 0.0, "end": 9.0, "keep": True, "text": "They said, quote, we have secured. All the power and components that we plan to bring online in 2027."}]
        cue = quote("Management confirmed:", "We have secured all power and components planned to bring online in 2027.", "Q3 Shareholder Letter")
        mot.check_cue_facts([cue], said, script)
        exact = "We have secured all the power and components we plan to bring online in 2027."
        self.assertEqual(cue["fact"]["your_words"], exact)
        self.assertTrue(ow.fix(cue, said, script))
        self.assertEqual(fl._quote_of("quote_highlight", cue["props"]), (exact, "Q3 Shareholder Letter"))
        self.assertEqual(cue["own_words"]["credited"], "")
        other = [{"start": 0.0, "end": 9.0, "keep": True, "text": "Let's talk about something else that has nothing to do with it at all."}]
        self.assertFalse(ow.fix(quote("", "We have secured all power for 2027.", "Q3 Letter"), other, script), "he didn't read it here")

    def test_putting_it_back_holds_it_again_and_it_stays_that_way(self):
        cue = quote()
        before = copy.deepcopy(cue["props"])
        ow.fix(cue, UNITS, SCRIPT)
        self.assertTrue(ow.undo(cue))
        self.assertEqual(cue["props"], before)
        self.assertNotIn("own_words", cue)
        self.assertIn(fl.check_cue(cue, fl.Evidence(UNITS, SCRIPT))["verdict"], fl.HELD)
        self.assertFalse(ow.fix(cue, UNITS, SCRIPT))
        self.assertTrue(ow.fix(cue, UNITS, SCRIPT, asked=True))
        self.assertFalse(ow.undo(quote()))

    def test_left_held_when_nothing_he_read_is_close(self):
        self.assertFalse(ow.fix(quote(before="Tesla deliveries", high="will double next year in Europe."), UNITS, SCRIPT))
        self.assertFalse(ow.fix(quote(), UNITS, ""), "the transcript alone isn't clean enough to show")
        skipped = [{**UNITS[0], "text": "Shares are up today and there is a lot of excitement in the market about it."}]
        self.assertFalse(ow.fix(quote(), skipped, SCRIPT), "he never read that line out")
        self.assertFalse(ow.fix(quote(start_sec=300.0, end_sec=305.0), UNITS, SCRIPT), "he said it at another moment")

    def test_never_touches_what_is_his_or_what_is_real(self):
        for extra in ({"user_edited": True}, {"user_custom": True}, {"own_words_off": True}):
            self.assertFalse(ow.fix(quote(**extra), UNITS, SCRIPT), extra)
        real = quote(before="", high="we will never sell a single coin", source="Tom Lee")
        self.assertFalse(ow.fix(real, UNITS, SCRIPT + "\n\nHe said “we will never sell a single coin” last week."))
        approved = quote()
        keys = {c["key"]: {} for c in fl.find_claims(approved)}
        self.assertFalse(ow.fix(approved, UNITS, SCRIPT, keys))

    def test_someone_elses_first_person_line_is_not_credited_to_him(self):
        line = "We want to bring online 1 gigawatt of capacity by the end of next year."
        unit = [{"start": 0.0, "end": 9.0, "text": line}]
        self.assertFalse(ow.fix(quote("We want to bring online 1 gigawatt", "of capacity by next year.", "Nebius CEO"), unit, line))

    def test_a_number_or_a_not_he_changed_while_reading_stops_it(self):
        line = "The Santa Claus rally covers the last 5 trading days of December and the first 2 trading days of January."
        cue = lambda: quote("The Santa Claus rally is officially the last five trading days of December", "and the first two of January.", "Seasonality")
        read = lambda text: [{"start": 0.0, "end": 9.0, "text": text}]
        self.assertTrue(ow.fix(cue(), read(line.replace("5", "five").replace("2", "two").replace("covers", "is defined as")), line))
        self.assertFalse(ow.fix(cue(), read(line.replace("5", "seven")), line))
        self.assertFalse(ow.fix(quote("The shares are not perpetual,", "so there is a maturity date"), read("So the shares are perpetual and there is a maturity date for those payments."),
                                "So the shares are not perpetual and there is a maturity date for those payments."))

    def test_the_button_accepts_a_looser_match_than_planning_does(self):
        line = "Back in October, Tom Lee called 5% a hard cap."
        read = [{"start": 0.0, "end": 9.0, "text": "Now, back in October, Tom Lee called 5% a hard cap."}]
        cue = quote("Back in October, management established clear treasury parameters, noting that 5% is a hard cap",
                    "to minimize constant equity dilution and accumulation.", "Tom Lee")
        self.assertFalse(ow.fix(cue, read, line))
        self.assertTrue(ow.fix(cue, read, line, asked=True))
        self.assertEqual(cue["props"]["source"], "Fundamentals of Investing")

    def test_page_footers_and_stage_directions_never_reach_the_screen(self):
        script = "The shares are perpetual, there's no maturity date when those payments end. AI | Script v1.2 They have to keep paying."
        cue = quote("They keep paying,", "no maturity date on the perpetual shares when payments end")
        ow.fix(cue, UNITS, script)
        self.assertNotIn("|", json.dumps(cue["props"]))

    def test_planning_fixes_it_but_a_plain_check_only_reports(self):
        for heal in (False, True):
            cue = quote()
            mot.audit_motion_cues_against_transcript([cue], UNITS, auto_heal_stale_years=heal, script_text=SCRIPT)
            self.assertEqual("own_words" in cue, heal)
            self.assertEqual(cue["fact"]["verdict"] == "verified", heal)


class SumsOfHisNumbers(unittest.TestCase):
    def check(self, fact, sum_):
        self.assertEqual(fact["verdict"], "verified", fact["claims"])
        self.assertIn(sum_, [c.get("sum") for c in fact["claims"]])

    def test_changes_worked_out_from_what_he_said(self):
        self.check(compare("$359M", "$211M", "-$148M net decline", "cash went from $359 million to $211 million"), "$359M − $211M = $148M")
        self.check(compare("$3.4B", "$25.0B", "+635% YoY", "from $3.4 billion to $25 billion"), "$3.4B to $25.0B = 635%")
        self.check(compare("37%", "45%", "Accelerated +800 bps", "growth went from 37% to 45%"), "45% − 37% = 800 bps")
        self.check(compare("52%", "$1.6T", "Existing shareholders get 48%", "owns 52% of a $1.6 trillion company"), "100% − 52% = 48%")

    def test_wrong_or_misleading_sums_stay_held(self):
        spoken = "it went from $359 million to $211 million"
        self.assertIn(compare("$359M", "$211M", "-$158M net decline", spoken)["verdict"], fl.HELD)
        self.assertIn(compare("$359M", "$211M", "+$148M increase", spoken)["verdict"], fl.HELD, "it went down")
        self.assertIn(compare("$359M", "$211M", "$148M", spoken)["verdict"], fl.HELD, "doesn't say what it is")
        self.assertIn(compare("37%", "45%", "Up 8%", "growth went from 37% to 45%")["verdict"], fl.HELD, "8 points, not 8%")
        self.assertIn(compare("$359M", "$212M", "-$147M decline", spoken)["verdict"], fl.HELD, "built on a number he didn't say")

    def test_made_up_splits_stay_held(self):
        slices = [{"label": "Core", "value": 55, "display": "55%"}, {"label": "Remaining", "value": 45, "display": "45%"}]
        fact = graphic("portfolio_allocation", {"title": "", "slices": slices}, "I put 55% into the core")
        self.assertIn(fact["verdict"], fl.HELD)

    def test_a_bridge_has_to_add_up(self):
        def bridge(end):
            return graphic("waterfall_bridge", {"title": "", "steps": [
                {"label": "Operating cash", "value": 281, "display": "$281.0M", "kind": "start"},
                {"label": "Capex", "value": -79.2, "display": "-$79.2M", "kind": "sub"},
                {"label": "Free cash flow", "value": end, "display": f"${end}M", "kind": "total"}]},
                "they made $281 million and spent $79.2 million")
        self.check(bridge(201.8), "$281.0M − $79.2M = $201.8M")
        self.assertIn(bridge(211.8)["verdict"], fl.HELD)


class OverTheApp(unittest.TestCase):
    def test_use_my_words_and_put_it_back(self):
        import clipcutter as cc
        saved = {}
        job = {"id": "j1", "analysis_json": json.dumps({"units": UNITS}), "script_text": SCRIPT, "visuals_json": "{}",
               "motion_json": json.dumps({"cues": [quote()], "phase3_modes": {}, "phase3_items": [], "fact_audit": {"x": 1}})}
        cc.app.config["TESTING"] = True

        class Conn:
            def execute(self, *_):
                return self

            def fetchone(self):
                return {**job, "motion_json": json.dumps(saved.get("motion")) if saved else job["motion_json"]}

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        with mock.patch.object(cc, "with_db", Conn), mock.patch.object(cc, "row_to_dict", dict), \
                mock.patch.object(cc, "_save_job_motion", lambda _id, m: saved.update(motion=copy.deepcopy(m))), \
                cc.app.test_client() as web:
            def put(**body):
                r = web.put("/api/roughcut/jobs/j1/motion", json={"cue_id": "q1", **body}, base_url="http://127.0.0.1:5557")
                return r.status_code, r.get_json()

            code, out = put(own_words=True)
            self.assertEqual(code, 200, out)
            self.assertEqual(out["motion"]["cues"][0]["fact"]["verdict"], "verified")
            self.assertFalse(out["motion"].get("fact_approvals"), "his words need no approval")
            code, out = put(own_words=False)
            self.assertIn(out["motion"]["cues"][0]["fact"]["verdict"], fl.HELD)
            self.assertEqual(put(own_words=False)[0], 400)


if __name__ == "__main__":
    unittest.main()
