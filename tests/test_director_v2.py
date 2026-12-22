"""Graphics director v2: one plan at the usual pace, checked facts, and Tevis's work left alone."""
import copy
import io
import json
import re
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cc_director_v2 as d2
import cc_motion as mot
import cc_short_video as sv
import cc_shorts as sh
import cc_shorts_director as sdir

LINE_SEC = 5.0
HEAD = {"Origin": "http://127.0.0.1:5557", "Host": "127.0.0.1:5557"}
NO_EXHIBITS = {"phase3_items": [], "reserved_windows": []}


def video(lines=120, **said):
    """A kept transcript of `lines` 5-second lines; said={"u12": "text"} replaces some of them."""
    return [{"uid": i, "start": i * LINE_SEC, "end": (i + 1) * LINE_SEC, "keep": True,
             "text": said.get(f"u{i}", "and that is how I think about it")} for i in range(lines)]


def moment(uid, claim, priority=1, kind="number"):
    return {"unit_ids": [f"u{uid}"], "claim": claim, "why": "w", "kind": kind, "priority": priority}


def stat(moment_id, number, unit_ids, unit="in revenue", **props):
    return {"moment": moment_id, "template": "stat_hero", "label": "x", "unit_ids": unit_ids,
            "props": {"pill": "Acme", "prefix": "$", "statNumber": number, "suffix": "B", "statUnit": unit, **props}}


class FakeAI:
    """Stands in for the models. `answers` maps a step to a reply, a list of replies, or a function of the prompt."""

    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def __call__(self, step, prompt, images):
        self.calls.append((step, prompt, images))
        reply = self.answers.get(step)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(prompt)
        if reply is None and step == "review":
            count = int(re.search(r"from 1 to (\d+)", prompt).group(1))
            reply = {"verdicts": [{"n": n, "verdict": "keep", "reason": ""} for n in range(1, count + 1)]}
        return json.dumps(reply)

    def prompts(self, step):
        return [p for s, p, _ in self.calls if s == step]


def run(units, ai, **kw):
    kw.setdefault("hybrid", NO_EXHIBITS)
    with mock.patch.object(mot, "fetch_ticker_history", return_value=None), \
            mock.patch.object(mot, "fetch_ticker_logo", return_value=""):
        return d2.plan(units, ask=ai, sheets=lambda cues: [b"jpeg"], **kw)


class Choosing(unittest.TestCase):
    def pick(self, moments, lines=120, density="high", own=(), blocked=()):
        tl = d2.Timeline(video(lines))
        return d2.choose(d2._candidates(moments, tl), list(own), tl, density, blocked)

    def test_the_usual_pace_and_never_more(self):
        # 10 minutes with a moment every 5 seconds: v1 gives about 50 graphics, and a few of these won't pass their checks.
        moments = [moment(i, f"${i + 11}B from plant {i}x{i}", 1 + i % 3) for i in range(120)]
        for density, most in (("high", 55), ("balanced", 19), ("hook_only", 6)):
            chosen, left = self.pick(moments, density=density)
            self.assertLessEqual(len(chosen), most, density)
            self.assertGreaterEqual(len(chosen), most * 0.8, density)
            self.assertEqual(len(chosen) + len(left), 120)
            self.assertTrue(all(x["reason"] for x in left))
            for one, two in zip(chosen, chosen[1:]):
                self.assertGreaterEqual(two["start_sec"], one["end_sec"] + 1.4)
            self.assertTrue(all(c["end_sec"] - c["start_sec"] >= 5.5 for c in chosen))
        self.assertTrue(all(c["start_sec"] < 60 for c in self.pick(moments, density="hook_only")[0]))

    def test_best_first(self):
        moments = [moment(i * 2, f"${i + 11}B from plant {i}x{i}", 2 if i < 30 else 1) for i in range(60)]
        chosen, left = self.pick(moments, density="balanced")
        self.assertEqual(len(chosen), 19)
        self.assertTrue(all(c["priority"] == 1 for c in chosen))

    def test_no_long_stretch_without_a_graphic(self):
        # Equal moments, most of them early on: the few late ones all get in.
        spots = [*range(0, 60, 2), 70, 80, 90, 100, 110]
        chosen, _ = self.pick([moment(u, f"${u + 11}B from plant {u}x{u}", 2) for u in spots], density="balanced")
        self.assertTrue({"u70", "u80", "u90", "u100", "u110"} <= {c["unit_ids"][0] for c in chosen})
        tl = d2.Timeline(video())
        self.assertEqual(d2.quiet_stretches([{"start_sec": t, "end_sec": t + 6} for t in range(0, 300, 20)], tl, "high"), [(286.0, 600.0)])

    def test_nothing_is_added_to_reach_a_number(self):
        self.assertEqual(self.pick([]), ([], []))
        self.assertEqual(len(self.pick([moment(5, "$4B backlog")])[0]), 1)

    def test_own_exhibits_use_up_the_ceiling(self):
        own = [{"start_sec": t, "end_sec": t + 3.0, "text": f"exhibit {t}"} for t in range(0, 600, 10)]
        chosen, left = self.pick([moment(119, "$4B backlog")], own=own)
        self.assertEqual(chosen, [])
        self.assertIn("limit", left[0]["reason"])

    def test_screen_time_is_capped(self):
        own = [{"start_sec": 0.0, "end_sec": 360.0, "text": "a long filing"}]
        chosen, left = self.pick([moment(75 + i * 5, f"${i + 11}B {w}") for i, w in enumerate(["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"])], own=own)
        covered = 360 + sum(c["end_sec"] - c["start_sec"] for c in chosen)
        self.assertLessEqual(covered, 408)
        self.assertIn("too much", left[-1]["reason"])

    def test_graphics_make_room_for_each_other(self):
        long = {**moment(10, "$4B backlog"), "unit_ids": ["u10", "u11"]}  # 50 to 59
        chosen, left = self.pick([long, moment(12, "9% margin")])
        self.assertEqual([(c["start_sec"], c["end_sec"]) for c in chosen], [(50.0, 58.5), (60.0, 65.6)])
        chosen, left = self.pick([long, moment(10, "9% margin")])
        self.assertEqual(len(chosen), 1)
        self.assertIn("Too close", left[0]["reason"])

    def test_gap_is_measured_on_the_edited_video(self):
        units = video(120)
        for u in units[12:60]:
            u["keep"] = False  # four minutes cut: line 60 now follows line 11
        tl = d2.Timeline(units)
        chosen, _ = d2.choose(d2._candidates([moment(11, "$4B backlog"), moment(60, "9% margin")], tl), [], tl, "high")
        self.assertEqual([c["start_sec"] for c in chosen], [55.0, 303.0])  # it waits for the one before it

    def test_title_card_is_left_clear(self):
        _, left = self.pick([moment(10, "$4B backlog")], blocked=[(49.0, 53.0)])
        self.assertIn("title card", left[0]["reason"])

    def test_same_point_twice(self):
        chosen, left = self.pick([moment(10, "BitMine holds 135,000 ETH"), moment(40, "135,000 ETH now owned by BitMine", 2)])
        self.assertEqual(len(chosen), 1)
        self.assertIn("same point", left[0]["reason"])
        for a, b, same in [
            ("Revenue grew 62% to $57B", "Data center revenue was $51B", False),
            ("Two suppliers control memory", "Memory supply sits with two suppliers", True),
            ("Nvidia guided to $65B in 2026", "Nvidia bought back $12B in 2026", False),
        ]:
            self.assertEqual(d2.same_claim(a, b), same, (a, b))

    def test_moments_must_point_at_kept_lines(self):
        units = video(20)
        units[7]["keep"] = False
        rows = [moment(7, "cut line"), moment(99, "no such line"), {"claim": "no lines"}, {**moment(3, "ok"), "priority": "high"}]
        found = d2._candidates(rows, d2.Timeline(units))
        self.assertEqual([c["claim"] for c in found], ["ok"])


class Planning(unittest.TestCase):
    UNITS = dict(u20="Acme made 45.2 billion dollars in revenue", u40="margins were 31 percent", u60="they hired 9000 people")

    def reader(self, *moments):
        return {"thesis": "Acme is growing", "sections": [], "candidates": list(moments)}

    def test_one_plan_sees_everything_and_cites_kept_lines(self):
        ai = FakeAI(read=self.reader(moment(20, "$45.2B revenue"), moment(40, "31% margin")),
                    design={"cues": [stat("m1", 45.2, ["u20"]), stat("m2", 31, ["u40"], "margin", prefix="", suffix="%")]})
        out = run(video(**self.UNITS), ai)
        self.assertEqual([c["props"]["statNumber"] for c in out["cues"]], [45.2, 31])
        self.assertEqual([s for s, _, _ in ai.calls], ["read", "fill", "design", "correct", "review"])
        self.assertIn("they hired 9000 people", ai.prompts("read")[0])
        self.assertIn("31% margin", ai.prompts("design")[0])
        for c in out["cues"]:
            self.assertTrue(c["evidence"]["unit_ids"])
            self.assertEqual(c["fact"]["verdict"], "verified")
        self.assertEqual(out["run"]["limit"], 55)

    def test_an_empty_plan_is_fine(self):
        ai = FakeAI(read=self.reader())
        self.assertEqual(run(video(), ai)["cues"], [])
        self.assertEqual([s for s, _, _ in ai.calls], ["read", "fill"])

    def test_wrong_number_gets_one_retry_then_goes(self):
        wrong, right = {"cues": [stat("m1", 54.2, ["u20"])]}, {"cues": [stat("m1", 45.2, ["u20"])]}
        ai = FakeAI(read=self.reader(moment(20, "revenue")), design=wrong, correct=right)
        self.assertEqual(run(video(**self.UNITS), ai)["cues"][0]["props"]["statNumber"], 45.2)
        self.assertIn("54.2", ai.prompts("correct")[0])

        ai = FakeAI(read=self.reader(moment(20, "revenue")), design=wrong, correct=wrong)
        out = run(video(**self.UNITS), ai)
        self.assertEqual(out["cues"], [])
        self.assertEqual(len(ai.prompts("correct")), 1)
        self.assertIn("54.2", out["left_out"][0]["reason"])
        self.assertEqual(out["left_out"][0]["cue"]["props"]["statNumber"], 54.2)

    def test_made_up_evidence_is_refused(self):
        for ids in (["u999"], [], None):
            ai = FakeAI(read=self.reader(moment(20, "revenue")), design={"cues": [stat("m1", 45.2, ids)]}, correct={"cues": []})
            self.assertEqual(run(video(**self.UNITS), ai)["cues"], [], ids)

    def test_only_the_signature_designs_and_no_decoration(self):
        ai = FakeAI(read=self.reader(moment(20, "revenue")),
                    design={"cues": [stat("m1", 45.2, ["u20"], docTitle="ANNUAL FILING", badge="+94%")]})
        self.assertNotIn("docTitle", run(video(**self.UNITS), ai)["cues"][0]["props"])
        other = {**stat("m1", 45.2, ["u20"]), "template": "verdict_gauge"}
        ai = FakeAI(read=self.reader(moment(20, "revenue")), design={"cues": [other]}, correct={"cues": [other]})
        self.assertEqual(run(video(**self.UNITS), ai)["cues"], [])

    def test_a_headline_needs_a_source_he_named(self):
        def news(source):
            row = {"moment": "m1", "template": "news_callout", "unit_ids": ["u20"],
                   "props": {"sourcePill": source, "headline": "Acme reports record revenue"}}
            ai = FakeAI(read=self.reader(moment(20, "record revenue")), design={"cues": [row]}, correct={"cues": [row]})
            return run(video(u20="Bloomberg says Acme had record revenue"), ai)["cues"]
        self.assertEqual(len(news("Bloomberg")), 1)
        self.assertEqual(news("Market News"), [])
        self.assertEqual(news("Reuters"), [])

    def test_two_designs_with_the_same_number(self):
        units = video(u20="revenue was 45.2 billion", u50="so revenue was 45.2 billion")
        ai = FakeAI(read=self.reader(moment(20, "sales this year"), moment(50, "growth engine", 2)),
                    design={"cues": [stat("m1", 45.2, ["u20"]), stat("m2", 45.2, ["u50"])]})
        out = run(units, ai)
        self.assertEqual([c["moment"] for c in out["cues"]], ["m1"])
        self.assertIn("same point", out["left_out"][0]["reason"])

    def test_the_reviewer_can_keep_fix_or_drop(self):
        verdicts = {"verdicts": [{"n": 1, "verdict": "keep", "reason": ""}, {"n": 2, "verdict": "fix", "reason": "the label says TODO"},
                                 {"n": 3, "verdict": "drop", "reason": "better on camera"}]}
        ai = FakeAI(read=self.reader(moment(20, "revenue"), moment(40, "margin"), moment(60, "headcount")), review=verdicts,
                    design={"cues": [stat("m1", 45.2, ["u20"]), stat("m2", 31, ["u40"], "TODO", prefix="", suffix="%"),
                                     stat("m3", 9000, ["u60"], "people", prefix="", suffix="")]},
                    fix={"cues": [stat("m2", 31, ["u40"], "margin", prefix="", suffix="%")]})
        out = run(video(**self.UNITS), ai)
        self.assertEqual([c["props"]["statUnit"] for c in out["cues"]], ["in revenue", "margin"])
        self.assertIn("the label says TODO", ai.prompts("fix")[0])
        self.assertEqual([x["reason"] for x in out["left_out"]], ["better on camera"])
        self.assertEqual(len(ai.prompts("review")), 1)  # one round, then stop

    def test_a_fix_still_goes_through_the_fact_lock(self):
        ai = FakeAI(read=self.reader(moment(20, "revenue")), design={"cues": [stat("m1", 45.2, ["u20"])]},
                    review={"verdicts": [{"n": 1, "verdict": "fix", "reason": "too small"}]}, fix={"cues": [stat("m1", 99, ["u20"])]})
        out = run(video(**self.UNITS), ai)
        self.assertEqual(out["cues"], [])
        self.assertIn("99", out["left_out"][0]["reason"])

    def test_unanswered_reviews_are_counted(self):
        ai = FakeAI(read=self.reader(moment(20, "revenue"), moment(40, "margin")),
                    design={"cues": [stat("m1", 45.2, ["u20"]), stat("m2", 31, ["u40"], "margin", prefix="", suffix="%")]},
                    review={"verdicts": [{"n": 1, "verdict": "keep"}]})
        out = run(video(**self.UNITS), ai)
        self.assertEqual((len(out["cues"]), out["run"]["unreviewed"]), (2, 1))

    def test_quiet_stretches_get_a_second_look(self):
        ai = FakeAI(read=self.reader(moment(20, "revenue")), fill=self.reader(moment(60, "headcount"), moment(20, "revenue again")),
                    design=lambda prompt: {"cues": [stat("m1", 45.2, ["u20"]), {**stat("f1", 9000, ["u60"], "people", prefix="", suffix=""), "template": "stat_hero"}]})
        out = run(video(**self.UNITS), ai)
        self.assertEqual([c["moment"] for c in out["cues"]], ["m1", "f1"])
        self.assertIn("0:00 to 1:40", ai.prompts("fill")[0])
        self.assertIn("- revenue", ai.prompts("fill")[0])
        self.assertGreater(out["run"]["quiet"], 0)
        ai = FakeAI(read=self.reader(moment(20, "revenue")), fill=d2.DirectorError("busy"), design={"cues": [stat("m1", 45.2, ["u20"])]})
        self.assertEqual(len(run(video(**self.UNITS), ai)["cues"]), 1)  # a thinner plan is better than none

    def test_a_spare_moment_takes_a_failed_ones_place(self):
        ai = FakeAI(read=self.reader(moment(20, "revenue"), moment(20, "margin", 2)), design={"cues": [stat("m1", 99, ["u20"])]}, correct={"cues": []},
                    more={"cues": [stat("m2", 31, ["u20"], "margin", prefix="", suffix="%")]})
        out = run(video(u20="revenue was 45.2 billion and margins were 31 percent"), ai)
        self.assertEqual([c["moment"] for c in out["cues"]], ["m2"])
        self.assertEqual([x["id"] for x in out["left_out"]], ["m1"])

    def test_neighbours_get_different_designs(self):
        ribbon = {"moment": "m2", "template": "lower_third_stat", "unit_ids": ["u40"], "props": {"kicker": "Acme", "headline": "31% margin"}}
        two = {"cues": [stat("m1", 45.2, ["u20"]), stat("m2", 31, ["u40"], "margin", prefix="", suffix="%")]}
        moments = self.reader(moment(20, "revenue"), moment(40, "margin"))
        out = run(video(**self.UNITS), FakeAI(read=moments, design=two, correct={"cues": [ribbon]}))
        self.assertEqual([c["template"] for c in out["cues"]], ["stat_hero", "lower_third_stat"])
        for second_try in ({"cues": []}, {"cues": [{**ribbon, "props": {"headline": "99% margin"}}]}):  # no better: keep the first one
            out = run(video(**self.UNITS), FakeAI(read=moments, design=two, correct=second_try))
            self.assertEqual([c["template"] for c in out["cues"]], ["stat_hero", "stat_hero"])
            self.assertEqual(out["left_out"], [])
        # The second try fails altogether: what passed the checks still stands.
        out = run(video(**self.UNITS), FakeAI(read=moments, design=two, correct=d2.DirectorError("busy")))
        self.assertEqual(len(out["cues"]), 2)

    def test_a_design_with_a_limit_keeps_to_it(self):
        def case(m, uid, word):
            return {"moment": m, "template": "bull_bear_matrix", "unit_ids": [uid], "props": {"title": word, "bullPoints": [f"{word} up"], "bearPoints": [f"{word} down"]}}
        rows = {"cues": [case("m1", "u20", "revenue"), stat("m2", 31, ["u40"], "margin", prefix="", suffix="%"), case("m3", "u60", "hiring")]}
        ai = FakeAI(read=self.reader(moment(20, "revenue"), moment(40, "margin"), moment(60, "hiring")), design=rows, correct=rows)
        out = run(video(**self.UNITS), ai)
        self.assertEqual([c["moment"] for c in out["cues"]], ["m1", "m2"])
        self.assertIn("once in a video", out["left_out"][0]["reason"])

    def test_every_design_it_may_use_is_described_and_real(self):
        for template, fields in d2._FIELDS.items():
            self.assertIn(template, mot.VALID_TEMPLATES)
            line = next(x for x in d2._DESIGNS.splitlines() if x.startswith(f"- {template}:"))
            shown = json.loads(re.search(r"\{.*\}", line).group(0))
            self.assertLessEqual(set(shown), fields, template)
            self.assertEqual(d2._tidy(template, shown), shown, template)

    def test_a_failed_step_stops_the_run(self):
        good = dict(read=self.reader(moment(20, "revenue")), design={"cues": [stat("m1", 45.2, ["u20"])]})
        for step, bad in [("read", {"oops": 1}), ("design", {"cues": "none"}), ("review", {"verdicts": []}),
                          ("review", d2.DirectorError("no answer"))]:
            with self.assertRaises(d2.DirectorError, msg=step):
                run(video(**self.UNITS), FakeAI(**{**good, step: bad}))
        with self.assertRaises(d2.DirectorError):
            run([], FakeAI())

    def test_the_price_chart_takes_a_place_under_the_ceiling(self):
        prices = {"pricePoints": [1.0, 2.0, 3.0], "companyName": "NVIDIA", "latestPrice": 3.0, "timeframe": "1Y", "dateLabels": [], "priceDates": []}
        units = video(16, u4="Nvidia is the stock today", u10="revenue was 45.2 billion")  # 80 s at balanced: two graphics
        ai = FakeAI(read=self.reader(moment(10, "revenue"), moment(14, "9000 hires", 2)), design={"cues": [stat("m1", 45.2, ["u10"])]})
        with mock.patch.object(mot, "fetch_ticker_history", return_value=prices), mock.patch.object(mot, "fetch_ticker_logo", return_value=""):
            out = d2.plan(units, ask=ai, sheets=lambda c: [b""], hybrid=NO_EXHIBITS, density="balanced")
        self.assertEqual([c["template"] for c in out["cues"]], ["stock_price_trace", "stat_hero"])
        self.assertIn("limit of 2", out["left_out"][0]["reason"])
        # No history: say so instead of drawing an empty chart.
        out = run(units, FakeAI(read=self.reader()))
        self.assertIn("No price history", out["left_out"][0]["reason"])

    def test_his_exhibits_and_edits_are_worked_around(self):
        hybrid = {"reserved_windows": [], "phase3_items": [
            {"placement_id": "a", "mode": "frame_gold", "start_sec": 100.0, "end_sec": 106.0, "caption": "Filing page 39"},
            {"placement_id": "b", "mode": "upgrade_motion", "start_sec": 200.0, "end_sec": 206.0, "caption": "Margin slide", "note": ""},
            {"placement_id": "c", "mode": "skip", "start_sec": 300.0, "end_sec": 306.0, "caption": "Skipped"}]}
        edited = {"id": "e1", "template": "stat_hero", "enabled": True, "user_edited": True, "start_sec": 300.0, "end_sec": 306.0,
                  "props": {"statNumber": 9000, "statUnit": "people hired"}}
        ai = FakeAI(read=self.reader(moment(20, "revenue"), moment(60, "9000 people hired"), moment(80, "a calm aside")),
                    design={"cues": [stat("s1", 31, ["u40"], "margin", prefix="", suffix="%")]})
        out = run(video(**self.UNITS), ai, hybrid=hybrid, survivors=[edited])
        self.assertEqual([c["moment"] for c in out["cues"]], ["s1"])  # his slide, redrawn at his time
        self.assertEqual(out["cues"][0]["start_sec"], 200.0)
        self.assertEqual(out["run"]["own"], 3)
        self.assertIn("Filing page 39", ai.prompts("read")[0])
        self.assertNotIn("Skipped", ai.prompts("read")[0])
        reasons = {x["id"]: x["reason"] for x in out["left_out"]}
        self.assertIn("Too close", reasons["m1"])
        self.assertIn("same point", reasons["m2"])

    def test_a_left_out_moment_can_be_designed_later(self):
        item = {"id": "m1", "unit_ids": ["u20"], "claim": "revenue", "why": "", "kind": "number", "priority": 2}
        with mock.patch.object(mot, "fetch_ticker_history", return_value=None):
            cue = d2.design_one(video(**self.UNITS), item, ask=FakeAI(design={"cues": [stat("m1", 54.2, ["u20"])]}))
            self.assertEqual(cue["fact"]["verdict"], "blocked")  # it comes back held, for Tevis to check
            with self.assertRaises(d2.DirectorError):
                d2.design_one(video(5), item, ask=FakeAI())


class ModelCalls(unittest.TestCase):
    def call(self, provider, reply, model="some-model"):
        sent = []

        def fake(req, timeout=0):
            sent.append(req)
            if isinstance(reply, Exception):
                raise reply
            return mock.MagicMock(__enter__=lambda s: io.BytesIO(json.dumps(reply).encode()), __exit__=lambda *a: False)

        with mock.patch("urllib.request.urlopen", fake), mock.patch.object(d2.time, "sleep"):
            try:
                return d2.call_model(provider, "SECRET", model, "hello", [b"img"]), sent
            except d2.DirectorError as e:
                return e, sent

    def test_key_travels_in_a_header_and_thinking_is_on(self):
        (text, tokens), sent = self.call("gemini", {
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "hidden", "thought": True}, {"text": "{}"}]}}],
            "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "thoughtsTokenCount": 7}})
        self.assertEqual((text, tokens), ("{}", {"input": 5, "output": 9}))
        self.assertNotIn("SECRET", sent[0].full_url)
        self.assertEqual(sent[0].get_header("X-goog-api-key"), "SECRET")
        self.assertEqual(json.loads(sent[0].data)["generationConfig"]["thinkingConfig"], {"thinkingLevel": "HIGH"})
        (text, tokens), sent = self.call("anthropic", {
            "stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}],
            "usage": {"input_tokens": 5, "output_tokens": 9}})
        self.assertEqual((text, tokens), ("{}", {"input": 5, "output": 9}))
        self.assertNotIn("temperature", json.loads(sent[0].data))

    def test_failures_are_reported_and_never_switch_model(self):
        for provider, reply, says in [
            ("gemini", {"promptFeedback": {"blockReason": "SAFETY"}}, "SAFETY"),
            ("gemini", {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]}, "MAX_TOKENS"),
            ("anthropic", {"stop_reason": "refusal", "content": []}, "refusal"),
            ("openai", {}, "Gemini or Claude"),
        ]:
            err, _ = self.call(provider, reply)
            self.assertIsInstance(err, d2.DirectorError)
            self.assertIn(says, str(err))
        for code, tries in ((503, 3), (400, 1), (403, 1)):
            err, sent = self.call("gemini", urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error":{"message":"nope"}}')))
            self.assertIsInstance(err, d2.DirectorError)
            self.assertEqual(len(sent), tries)
            self.assertEqual({r.full_url for r in sent}, {sent[0].full_url})

    def test_free_key_limits(self):
        def limited(body):
            with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: (_ for _ in ()).throw(
                    urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(json.dumps({"error": {"message": "quota", "details": [body]}}).encode())))) as sent, \
                    mock.patch.object(d2.time, "sleep") as slept, self.assertRaises(d2.DirectorError) as err:
                d2.call_model("gemini", "SECRET", "some-model", "hello")
            return str(err.exception), sent.call_count, [c.args[0] for c in slept.call_args_list]
        self.assertEqual(limited({"retryDelay": "37s"})[1:], (3, [38.0, 38.0]))  # wait as long as Google asks
        says, tries, _ = limited({"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"})
        self.assertEqual(tries, 1)
        self.assertIn("tomorrow", says)
        self.assertEqual(d2.pick_models({}, "gemini"), {"plan": "gemini-helium", "review": "gemini-helium"})


class ContactSheets(unittest.TestCase):
    def test_overlays_sit_on_the_real_frame(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGBA", (1920, 1080), (0, 0, 255, 255)).save(f"{tmp}/card.png")
            Image.new("RGBA", (1920, 1080), (0, 0, 0, 0)).save(f"{tmp}/ribbon.png")
            buf = io.BytesIO()
            Image.new("RGB", (960, 540), (255, 0, 0)).save(buf, "PNG")
            cues = [{"id": "a", "start_sec": 0, "end_sec": 6, "transparent": False}, {"id": "b", "start_sec": 10, "end_sec": 16, "transparent": True}]
            stills = {"a": f"{tmp}/card.png", "b": f"{tmp}/ribbon.png"}
            with mock.patch.object(d2, "video_frame", return_value=buf.getvalue()) as frame:
                sheet = Image.open(io.BytesIO(d2.contact_sheets(cues, stills, "v.mp4")[0]))
            frame.assert_called_once_with("v.mp4", 13.0)
            self.assertGreater(sheet.getpixel((480, 300))[2], 200)
            self.assertGreater(sheet.getpixel((1460, 300))[0], 200)
            with mock.patch.object(d2, "video_frame", return_value=None):  # macOS kept us out of the folder
                sheet = Image.open(io.BytesIO(d2.contact_sheets(cues, stills, "v.mp4")[0]))
            self.assertAlmostEqual(sheet.getpixel((1460, 300))[0], 112, delta=6)
            self.assertEqual(len(d2.contact_sheets([cues[0]] * 7, stills, "")), 2)


def spoken(text, step=0.5):
    return [{"word": w, "start": round(i * step, 2), "end": round(i * step + step, 2)} for i, w in enumerate(text.split())]


def beat(trigger, number, priority=1, unit="subscribers", **extra):
    return {"kind": "motion", "trigger_phrase": trigger, "start": 0, "duration_sec": 4, "priority": priority, "template": "short_stat_punch",
            "purpose": f"{number} {unit}", "props": {"statNumber": number, "suffix": "%", "statUnit": unit}, **extra}


class Shorts(unittest.TestCase):
    TEXT = " ".join(f"{name} went up {n} percent this year and I think that matters a lot for them now" for name, n in
                    [("alpha", 11), ("bravo", 22), ("charlie", 33), ("delta", 44), ("echo", 55)])  # 5 x 8.5 s

    def plan(self, rows, spec=None, fixed=(), density="high", **kw):
        words = spoken(self.TEXT)
        self.asked = []

        def correct(wrong):
            self.asked.append(wrong)
            return list(fixed)
        return sdir.plan_short_graphics(rows, correct=correct, spec=spec or {}, words=words, total_dur=words[-1]["end"],
                                        hold=kw.pop("hold", 0.0), density=density, ticker="ACME")

    ROWS = [beat("alpha went up", 11, 3, "alpha growth"), beat("bravo went up", 22, 1, "bravo growth"), beat("charlie went up", 33, 2, "charlie growth"),
            beat("delta went up", 44, 1, "delta growth"), beat("echo went up", 55, 1, "echo growth")]

    def test_pace_and_priority(self):
        for density, want in (("light", [22, 33, 44, 55]), ("balanced", [11, 22, 33, 44, 55]), ("high", [11, 22, 33, 44, 55])):
            beats, left = self.plan(self.ROWS, density=density)
            self.assertEqual([b["props"]["statNumber"] for b in beats], want, density)
            self.assertEqual(len(beats) + len(left), 5)
        self.assertEqual(sdir.short_graphics_limit("every_stat", 42.5, spoken(self.TEXT)), 5)
        self.assertEqual(sdir.short_graphics_limit("every_stat", 42.5, spoken("no figures here at all")), 0)
        self.assertEqual(self.plan([]), ([], []))

    def test_graphics_sit_on_their_words_and_never_overlap(self):
        beats, _ = self.plan([beat("alpha went up", 11, unit="alpha growth", duration_sec=30), beat("bravo went up", 22, unit="bravo growth")])
        self.assertEqual([(b["start"], b["end"]) for b in beats], [(0.0, 6.0), (8.5, 12.5)])
        self.assertEqual(len({b["id"] for b in beats}), 2)

    def test_wrong_numbers_get_one_correction(self):
        beats, left = self.plan([beat("alpha went up", 99)], fixed=[{**beat("alpha went up", 11), "n": "0"}])
        self.assertEqual(([b["props"]["statNumber"] for b in beats], left), ([11], []))
        beats, left = self.plan([beat("alpha went up", 99), beat("never said this at all zebra", 22)])
        self.assertEqual((beats, len(self.asked)), ([], 1))
        self.assertIn("99", left[0]["reason"])
        self.assertIn("isn't said", left[1]["reason"])

    def test_same_number_twice(self):
        beats, left = self.plan([beat("alpha went up", 11), beat("charlie went up", 11, 2)])
        self.assertEqual(len(beats), 1)
        self.assertIn("already makes this point", left[0]["reason"])

    def test_uploads_and_edits_always_stay(self):
        spec = {"custom_assets": [{"id": "a1", "kind": "image", "path": "/x/chart.png", "note": "charlie went up"}, {"id": "a2", "kind": "image", "path": "/x/two.png", "note": "delta went up"}],
                "beats": [beat("echo went up", 55, unit="echo growth", id="b1", start=34.0, end=37.0, user_edited=True), beat("alpha went up", 11, id="b2", start=0, end=4)]}
        beats, left = self.plan([{"kind": "image", "asset_id": "a1", "trigger_phrase": "charlie went up"}, *self.ROWS], spec=spec, density="light")
        self.assertEqual({b.get("asset_id") for b in beats if b["kind"] == "image"}, {"a1", "a2"})
        self.assertEqual([b["props"]["statNumber"] for b in beats if b["kind"] == "motion"], [22, 55])  # his, and one more to make four
        self.assertEqual(len(left), 4)
        self.assertEqual(len({b["id"] for b in beats}), 4)

    def test_tevis_is_on_screen_between_graphics(self):
        beats, _ = self.plan(self.ROWS[1:2])
        spec = {"beats": beats, "words": spoken(self.TEXT), "camera_between_beats": True}
        for layout in ("presenter_cutout", "split_media_top"):
            got = sv.plan_intro_and_beats(spec, 42.5, layout)["beats"]
            self.assertEqual(sv.camera_spans(got, 42.5), [(0.0, 8.5), (12.5, 42.5)])
            self.assertEqual(sv.camera_spans(sv.plan_intro_and_beats({**spec, "beats": []}, 42.5, layout)["beats"], 42.5), [(0.0, 42.5)])
        old = sv.plan_intro_and_beats({**spec, "camera_between_beats": False}, 42.5, "presenter_cutout")["beats"]
        self.assertEqual((sv.camera_spans(old, 42.5), old[-1]["end"]), ([], 42.5))

    def test_prompt_gives_the_pace_once(self):
        kw = dict(ticker="ACME", title="t", total_dur=60.0, timed_transcript="x", motion_density="every_stat")
        old, new = sdir._build_shorts_director_prompt(**kw), sdir._build_shorts_director_prompt(**kw, limit=5)
        self.assertIn("EVERY distinct spoken statistic", old)
        for quota in ("target beats", "Include at least ONE", "EVERY distinct", "2 TO 4", "2 to 4"):
            self.assertNotIn(quota, new)
        self.assertIn("Aim for about 5 graphics", new)
        self.assertIn('"priority": 1', new)


class InTheApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import clipcutter as cc
        cc.init_db()
        cls.cc = cc
        cls.client = cc.app.test_client()

    def setUp(self):
        self.units = video(u20="Acme made 45.2 billion dollars in revenue", u40="margins were 31 percent")
        self.job = "dirv2" + str(time.time_ns())[-8:]
        self.old = {"id": "m_old", "template": "stat_hero", "enabled": True, "start_sec": 500.0, "end_sec": 506.0, "duration_sec": 6.0,
                    "label": "old", "status": "planned", "props": {"statNumber": 31, "suffix": "%", "statUnit": "margin"}}
        with self.cc.with_db() as conn:
            conn.execute("INSERT INTO roughcut_jobs (id, video_path, video_filename, status, analysis_json, motion_json, created_at, updated_at) "
                         "VALUES (?, '', 'acme.mp4', 'ready', ?, ?, datetime('now'), datetime('now'))",
                         (self.job, json.dumps({"units": self.units}), json.dumps({"cues": [self.old]})))
            conn.commit()
        self.cfg = {**self.cc.load_config(), "motion_director_version": "v2", "motion_director_api_key": "k"}
        self.patches = [
            mock.patch.object(self.cc, "load_config", lambda: copy.deepcopy(self.cfg)),
            mock.patch.object(d2, "draw_stills", lambda *a, **k: [b""]),
            mock.patch.object(mot, "fetch_ticker_history", return_value=None),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._delete)

    def _delete(self):
        with self.cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (self.job,))
            conn.commit()

    def ai(self, **answers):
        fake = FakeAI(**answers)

        def make(provider, key, models, used):
            used.update({"provider": provider, "model": models["plan"], "review_model": models["review"], "calls": 1})
            return fake
        p = mock.patch.object(d2, "make_ask", make)
        p.start()
        self.addCleanup(p.stop)
        return fake

    def post(self, path, body):
        d = self.client.post(f"/api/roughcut/jobs/{self.job}/motion/{path}", json=body, headers=HEAD).get_json()
        self.assertTrue(d.get("async"), d)
        for _ in range(200):
            t = self.client.get(f"/api/bg-tasks/{d['task_id']}", headers=HEAD).get_json()
            if t["status"] != "running":
                return t
            time.sleep(0.02)
        self.fail("still running")

    def saved(self):
        with self.cc.with_db() as conn:
            return json.loads(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (self.job,)).fetchone()[0])

    def good(self, **extra):
        return self.ai(read={"candidates": [moment(20, "revenue"), moment(21, "a second look")]},
                       design={"cues": [stat("m1", 45.2, ["u20"])]}, **extra)

    def test_v1_is_the_default(self):
        from cc_config import DEFAULT_CONFIG
        self.assertEqual(DEFAULT_CONFIG["motion_director_version"], "v1")
        self.cfg["motion_director_version"] = "v1"
        self.good()
        with mock.patch.object(mot, "generate_motion_cues", return_value=([], "gemini:x")) as v1:
            d = self.client.post(f"/api/roughcut/jobs/{self.job}/motion/generate", json={}, headers=HEAD).get_json()
        v1.assert_called_once()
        self.assertNotIn("async", d)

    def test_run_replaces_the_plan_and_records_how(self):
        self.good()
        t = self.post("generate", {"density": "high"})
        self.assertEqual(t["status"], "done", t)
        plan = self.saved()
        self.assertEqual([c["props"]["statNumber"] for c in plan["cues"]], [45.2])
        self.assertEqual(plan["left_out"][0]["claim"], "a second look")
        self.assertEqual((plan["director_run"]["version"], plan["director_run"]["model"]), ("v2", "gemini-helium"))
        self.assertIn("seconds", plan["director_run"])

    def test_a_failure_keeps_the_previous_plan(self):
        before = self.saved()
        self.good(review=d2.DirectorError("gemini-helium is not responding."))
        t = self.post("generate", {})
        self.assertEqual((t["status"], t["error"]), ("error", "gemini-helium is not responding."))
        self.assertEqual(self.saved(), before)

    def test_what_tevis_edited_survives(self):
        self.client.put(f"/api/roughcut/jobs/{self.job}/motion", json={"cue_id": "m_old", "label": "mine now"}, headers=HEAD)
        self.good()
        self.post("generate", {})
        self.assertEqual([c["label"] for c in self.saved()["cues"]], ["x", "mine now"])

    def test_adding_a_left_out_graphic(self):
        self.good()
        self.post("generate", {})
        self.ai(design={"cues": [stat("m2", 77, ["u21"])]})
        t = self.post("left-out", {"id": "m2"})
        self.assertEqual(t["status"], "done", t)
        self.assertIn("held until you check", t["result"]["message"])
        plan = self.saved()
        self.assertEqual(plan["left_out"], [])
        added = next(c for c in plan["cues"] if c["props"]["statNumber"] == 77)
        self.assertTrue(added["user_edited"])
        r = self.client.post(f"/api/roughcut/jobs/{self.job}/motion/left-out", json={"id": "m2"}, headers=HEAD)
        self.assertEqual(r.status_code, 404)


class ShortsInTheApp(InTheApp):
    """The same switch and failure rules, on a Short."""

    def setUp(self):
        super().setUp()
        self.words = spoken(Shorts.TEXT)
        self.short = sh.create_short_job(source_kind="companion", source_id="", project_id="", title="Acme", ticker="ACME", layout="presenter_cutout",
                                         matting_mode="rvm", spec={"segments": [{"start": 0.0, "end": 42.5}], "words": self.words, "beats": [], "motion_density": "high"})["id"]
        for p in (mock.patch.object(sdir, "_load_source_words_and_kept_spans", return_value=([], [])),
                  mock.patch.object(sdir, "load_config", lambda: copy.deepcopy(self.cfg))):
            p.start()
            self.addCleanup(p.stop)

    def _delete(self):
        super()._delete()
        with self.cc.with_db() as conn:
            conn.execute("DELETE FROM short_jobs WHERE id = ?", (self.short,))
            conn.commit()

    def test_v1_is_the_default(self):
        self.cfg["motion_director_version"] = "v1"
        with mock.patch.object(sdir, "_call_director_llm", return_value=(None, "")) as v1:
            sdir.direct_short_job(self.short)
            self.cfg["motion_director_version"] = "v2"
            sdir.direct_short_job(self.short, director="v1")
        self.assertEqual(v1.call_count, 2)
        self.assertFalse(sh.get_short_job(self.short)["spec"]["camera_between_beats"])

    def test_run_replaces_the_plan_and_records_how(self):
        ai = self.ai(design={"banner": {"headline": "Acme is growing"}, "beats": [beat("bravo went up", 22), beat("charlie went up", 77, 2)]}, correct={"beats": []})
        sdir.direct_short_job(self.short)
        spec = sh.get_short_job(self.short)["spec"]
        self.assertEqual([b["props"]["statNumber"] for b in spec["beats"]], [22])
        self.assertEqual(spec["left_out_beats"][0]["beat"]["props"]["statNumber"], 77)
        self.assertTrue(spec["camera_between_beats"])
        self.assertEqual((spec["director_run"]["model"], spec["producer_brief"]["engine"]), ("gemini-helium",) * 2)
        self.assertEqual([s for s, _, _ in ai.calls], ["design", "correct"])
        # Switching the tightened cut must not stretch graphics back over him.
        sdir.toggle_short_tightening(self.short, tighten=False)
        again = sh.get_short_job(self.short)["spec"]["beats"]
        self.assertEqual([(b["start"], b["end"]) for b in again], [(b["start"], b["end"]) for b in spec["beats"]])

    def test_a_failure_keeps_the_previous_plan(self):
        before = sh.get_short_job(self.short)["spec"]
        self.ai(design=d2.DirectorError("gemini-helium is not responding."))
        with mock.patch.object(sdir, "_call_director_llm") as v1, self.assertRaises(d2.DirectorError):
            sdir.direct_short_job(self.short)
        v1.assert_not_called()
        self.assertEqual(sh.get_short_job(self.short)["spec"], before)

    test_what_tevis_edited_survives = test_adding_a_left_out_graphic = None


if __name__ == "__main__":
    unittest.main()
