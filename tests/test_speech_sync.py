"""Graphics that follow his words: his exhibits, follow the money and price target math."""
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cc_director_v2 as d2
import cc_factlock as fl
import cc_motion as mot
import cc_motion_registry as reg
import cc_speech_sync as ss

ROOT = Path(__file__).resolve().parents[1]

MATH = [
    "On the bearish side they do $3 billion in revenue at 20 % net margin.",
    "That's about $600 million in net income or $2 .93 per share.",
    "At 15 times earnings that's roughly $44 for the stock.",
    "In the base case $4 billion in revenue and 30 % margins.",
    "At a 22 earnings multiple we're at about $129 a share.",
    "So relative to the $90 we're sitting at now that is a wide range.",
    "Let me know what you think.",
]
CASES = [{"name": "Bear", "revenue": "$3B", "margin": "20%", "eps": "$2.93", "multiple": "15x", "price": "$44"},
         {"name": "Base", "revenue": "$4B", "margin": "30%", "multiple": "22x", "price": "$129"}]
MONEY = ["NVIDIA is giving Amazon up to 364 days to pay.", "It lent $15.7 billion to Oracle and wants to help",
         "raise $17 billion for Anthropic.", "And all of it comes back as chip sales.", "That is the risk."]
FLOW = {"title": "NVIDIA helps customers pay", "turn": "It comes back as chip sales", "hub": "NVIDIA", "parties": [
    {"name": "Amazon", "gives": "364 days to pay", "planned": False, "returns": True},
    {"name": "Oracle", "gives": "$15.7B loan", "planned": False, "returns": True},
    {"name": "Anthropic", "gives": "$17B raise", "planned": True, "returns": True}]}


def units(lines, start=100.0, word=0.4, cut_after=None):
    """Kept lines with word times. `cut_after` puts a 20 second mistake he cut after that line."""
    out, t = [], start
    for i, text in enumerate(lines):
        ws = [{"word": w, "start": round(t + j * word, 2), "end": round(t + (j + 0.9) * word, 2)} for j, w in enumerate(text.split())]
        end = round(t + len(ws) * word, 2)
        out.append({"uid": i, "start": t, "end": end, "keep": True, "text": text, "words": ws})
        t = end + 0.2
        if i == cut_after:
            out.append({"uid": 100 + i, "start": t, "end": t + 20, "keep": False, "text": "At 22 no wait $4 billion",
                        "words": [{"word": w, "start": t + j, "end": t + j + 0.5} for j, w in enumerate("At 22 no wait $4 billion".split())]})
            t += 20
    return out


def cue(template, props, U, **extra):
    s, e = U[0]["start"], U[-1]["end"]
    return {"id": "m1", "enabled": True, "template": template, "label": "x", "start_sec": s, "end_sec": e, "duration_sec": round(e - s, 2),
            "status": "rendered", "look": "clean", "props": copy.deepcopy(props), **extra}


def when(U, text, word, nth=0):
    line = next(u for u in U if u["keep"] and u["text"].startswith(text))
    return round([w for w in line["words"] if w["word"].strip(".,") == word][nth]["start"] - U[0]["start"], 2)


class Timing(unittest.TestCase):
    def test_each_figure_arrives_as_he_says_it(self):
        for cut in (None, 2):
            U = units(MATH, cut_after=cut)
            c = cue("price_math", {"title": "t", "today": "$90", "cases": CASES}, U)
            self.assertEqual(mot._design_version(c), 2, "an old render had labels over each other")
            self.assertEqual(ss.sync([c], U), 1)
            bear, base = c["props"]["speech"]["at"]
            self.assertEqual((bear["revenue"], bear["margin"], bear["multiple"], bear["price"]),
                             (when(U, "On the", "$3"), when(U, "On the", "20"), when(U, "At 15", "15"), when(U, "At 15", "$44")))
            self.assertEqual((base["revenue"], base["multiple"], base["price"]),
                             (when(U, "In the base", "$4"), when(U, "At a 22", "22"), when(U, "At a 22", "$129")))
            self.assertEqual(bear["profit"], when(U, "That's about", "$600"))
            self.assertAlmostEqual(c["props"]["speech"]["endAt"], when(U, "So relative", "So"), delta=0.7)
            self.assertEqual(c["status"], "planned")

    def test_a_figure_he_skips_still_arrives_in_order(self):
        U = units([MATH[0], MATH[2]])
        c = cue("price_math", {"cases": [{**CASES[0], "multiple": "16x", "price": "$47"}]}, U)
        ss.sync([c], U)
        at = c["props"]["speech"]["at"][0]
        self.assertTrue(at["start"] < at["revenue"] < at["margin"] < at["profit"] < at["multiple"] < at["price"], at)

    def test_each_company_arrives_as_he_names_it(self):
        U = units(MONEY)
        c = cue("money_flow", FLOW, U)
        ss.sync([c], U)
        speech = c["props"]["speech"]
        self.assertEqual(speech["at"], [round(when(U, a, b) - 0.2, 2) for a, b in (("NVIDIA", "Amazon"), ("It lent", "Oracle"), ("raise", "Anthropic"))])
        self.assertAlmostEqual(speech["turnAt"], when(U, "And all", "And"), delta=0.5)

    def test_words_he_never_says_leave_the_graphic_to_pace_itself(self):
        U = units(["Something else entirely is going on here today."])
        cues = [cue("price_math", {"cases": CASES}, U), cue("money_flow", FLOW, U)]
        ss.sync(cues, U)
        self.assertFalse(any("speech" in c["props"] for c in cues))

    def test_only_worked_out_again_when_something_changed(self):
        U = units(MATH)
        c = cue("price_math", {"cases": CASES}, U)
        ss.sync([c], U)
        c["status"], h = "rendered", mot._cue_hash(c)
        self.assertEqual((ss.sync([c], U), c["status"], mot._cue_hash(c)), (0, "rendered", h))
        c["start_sec"] += 1.0
        self.assertEqual(ss.sync([c], U), 1)
        self.assertNotEqual(mot._cue_hash(c), h)
        c["props"].pop("speech")  # a save from the builder can drop it
        self.assertEqual(ss.sync([c], U), 1)
        self.assertIn("speech", c["props"])
        self.assertEqual(ss.sync([{**c, "enabled": False, "speech_sig": ""}], U), 0)


class Exhibits(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = str(Path(d.name) / "page.png")
        Image.new("RGB", (1600, 800), "white").save(self.path)
        self.U = units(["Broadcom extended vendor financing to two customers in the form of guarantees", "and that is a lot of money to have out there right now"])
        self.focus = [{"at": 0.4, "end": 4.0, "kind": "text", "text": "extended vendor financing", "boxes": [[0.1, 0.3, 0.4, 0.05]], "score": 5.0}]
        p = mock.patch.object(ss.ef, "read_page", return_value=[])
        self.read = p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(ss.ef, "find_focus", side_effect=lambda *a, **k: copy.deepcopy(self.focus))
        p.start()
        self.addCleanup(p.stop)

    def exhibit(self, **extra):
        return cue("media_showcase", {"imagePath": self.path, "headline": "Vendor financing"}, self.U, **extra)

    def test_follows_him_in_the_clean_look_only(self):
        c = self.exhibit()
        ss.sync([c], self.U)
        self.assertEqual(c["props"]["speech"], {"focus": [{k: v for k, v in self.focus[0].items() if k != "score"}], "imageRatio": 2.0, "lightPage": True})
        self.assertEqual(ss.sync([c], self.U), 0)
        self.assertEqual(self.read.call_count, 1)
        c.pop("look")  # he went back to the classic look
        self.assertEqual(ss.sync([c], self.U), 1)
        self.assertNotIn("speech", c["props"])

    def test_still_when_he_says_so_or_nothing_matches(self):
        c = self.exhibit(hold_still=True)
        self.assertEqual(ss.sync([c], self.U), 0)
        self.focus = []
        c = self.exhibit()
        ss.sync([c], self.U)
        self.assertEqual((c["status"], "speech" in c["props"]), ("rendered", False))
        self.focus = [{"at": c["duration_sec"] - 1.0, "kind": "number", "text": "1", "boxes": [[0, 0, 0.1, 0.1]]}]
        c = self.exhibit()
        ss.sync([c], self.U)
        self.assertNotIn("speech", c["props"], "too late in the clip to see")

    def test_an_exhibit_that_cannot_be_read_still_renders(self):
        with mock.patch.object(ss.ef, "read_page", side_effect=PermissionError("Downloads")), self.assertLogs(ss.log, "WARNING"):
            c = self.exhibit()
            ss.sync([c], self.U)
        self.assertNotIn("speech", c["props"])

    def test_replanning_keeps_the_match_and_his_choice(self):
        c = self.exhibit(source_placement_id="p1")
        ss.sync([c], self.U)
        fresh = {k: v for k, v in self.exhibit(source_placement_id="p1").items() if k != "look"}
        fresh["status"] = "planned"
        out = mot.weave_cues_with_framed_phase3([], [copy.deepcopy(fresh)], previous_cues=[c])[0]
        self.assertEqual((out["props"], out["speech_sig"]), (c["props"], c["speech_sig"]))
        self.assertEqual(ss.sync([out], self.U), 0)
        moved = mot.weave_cues_with_framed_phase3([], [{**copy.deepcopy(fresh), "start_sec": 101.0}], previous_cues=[c])[0]
        self.assertNotIn("speech", moved["props"])
        out = mot.weave_cues_with_framed_phase3([], [copy.deepcopy(fresh)], previous_cues=[{**c, "hold_still": True}])[0]
        self.assertTrue(out["hold_still"])


class Checks(unittest.TestCase):
    def fact(self, template, props, lines, approvals=None):
        U = units(lines)
        return fl.check_cue(cue(template, props, U), fl.Evidence(U), approvals)

    def test_the_sum_is_worked_out_and_his_price_has_to_match(self):
        bear, base = fl.price_cases({"cases": CASES})
        self.assertAlmostEqual(bear["price"], 43.95, places=2)
        self.assertAlmostEqual(base["price"], 128.92, places=2)  # the share count comes from the bear case
        self.assertEqual(fl.chart_problem("price_math", {"cases": CASES}), "")
        wrong = [{**CASES[0], "price": "$52"}]
        self.assertEqual(fl.chart_problem("price_math", {"cases": wrong}), "Bear: this comes to $44 a share, not $52")
        c, approvals = cue("price_math", {"cases": wrong}, units(MATH)), {}
        self.assertTrue(fl.is_held({"fact": fl.check_cue(c, fl.Evidence(units(MATH), ""), approvals)}))
        fl.keep(c, approvals)
        self.assertFalse(fl.is_held({"fact": fl.check_cue(c, fl.Evidence(units(MATH), ""), approvals)}), "he was told, and it's his call")

    def test_a_sum_with_a_piece_missing_is_stopped(self):
        case = {"name": "Bull", "revenue": "$4B", "margin": "30%", "multiple": "22x"}
        for props, why in [({"cases": [case]}, "share count"), ({"cases": [{**case, "eps": "$5", "multiple": ""}]}, "multiple"),
                           ({"cases": [{"multiple": "20x"}]}, "revenue and a profit margin"), ({"cases": []}, "no cases"),
                           ({"cases": [{**case, "eps": "$5.86"}], "shares": "300M"}, "share count gives")]:
            self.assertIn(why, fl.missing_data("price_math", props) or fl.chart_problem("price_math", props))
        self.assertEqual(fl.chart_problem("price_math", {"cases": [case], "shares": "205M"}), "")
        self.assertEqual(fl.chart_problem("price_math", {"cases": [{"eps": "$5", "multiple": "30x", "price": "$150"}]}), "")

    def test_the_engine_reads_and_sums_figures_the_same_way(self):
        src = (ROOT / "motion_engine/src/CleanNext.tsx").read_text()
        for part in ("trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z])", "profit = revenue * margin", "price: eps * multiple"):
            self.assertIn(part, src)
        for text, value in [("$4.8B", 4.8e9), ("$600 million", 6e8), ("15x", 15), ("205M", 2.05e8), ("$2.93", 2.93), ("", None), ("-$3B", -3e9)]:
            self.assertEqual(fl.amount(text), value)
        self.assertEqual((fl.amount("20%", True), fl.amount(0.2, True), fl.amount(20, True)), (0.2, 0.2, 0.2))

    def test_every_one_waits_for_his_ok(self):
        for template, props, lines, says in (("price_math", {"today": "$90", "cases": CASES}, MATH, "Bear: $3B × 20% × 15 = $44 a share"),
                                             ("money_flow", FLOW, MONEY, "NVIDIA to Anthropic: $17B raise (planned, not paid yet), expected to come back to NVIDIA")):
            fact = self.fact(template, props, lines)
            left = [c for c in fact["claims"] if c["verdict"] != "verified"]
            self.assertEqual([c["kind"] for c in left], ["review"], left)
            self.assertIn(says, left[0]["shown"])
            self.assertEqual(fl.needs_fixing(fact), [])
            c, ok = cue(template, props, units(lines)), {}
            fl.approve(c, ok, [left[0]["key"]])
            self.assertEqual(self.fact(template, props, lines, ok)["verdict"], "verified")
            changed = copy.deepcopy(props)
            changed["parties" if template == "money_flow" else "cases"][0]["name"] = "Meta"
            self.assertEqual(self.fact(template, changed, lines, ok)["verdict"], "check")

    def test_the_note_shows_the_price_on_the_graphic(self):
        bull = {"name": "Bull", "revenue": "$4.8B", "margin": "35%", "multiple": "28x", "price": "$229"}  # works out to $229.71
        self.assertIn("= $229 a share", fl.review_text("price_math", {"cases": [CASES[0], bull]}))
        bull.pop("price")
        self.assertIn("= $230 a share", fl.review_text("price_math", {"cases": [CASES[0], bull]}))

    def test_editing_is_not_an_ok_for_the_rest(self):
        U = units(MONEY)
        before, after, ok = cue("money_flow", FLOW, U), cue("money_flow", {**FLOW, "parties": [{**FLOW["parties"][0], "gives": "300 days to pay"}, *FLOW["parties"][1:]]}, U), {}
        fl.approve_edits(before, after, ok)
        self.assertEqual([c["kind"] for c in fl.check_cue(after, fl.Evidence(U), ok)["claims"] if c["verdict"] != "verified"], ["review"])
        fl.approve(before, ok, [c["key"] for c in fl.find_claims(before) if c["kind"] == "review"])
        fl.approve_edits(before, after, ok)
        self.assertEqual(fl.check_cue(after, fl.Evidence(U), ok)["verdict"], "verified")

    def test_a_made_up_number_is_blocked(self):
        fact = self.fact("money_flow", {**FLOW, "parties": [{**FLOW["parties"][1], "gives": "$40B loan"}]}, MONEY)
        self.assertEqual([c["shown"] for c in fl.needs_fixing(fact)], ["$40B loan"])

    def test_ways_he_says_a_multiple(self):
        for text in ("a 28 earnings multiple", "a multiple of 28", "a 28 forward P/E multiple", "28 times earnings"):
            self.assertEqual(fl.match_number(fl.read_numbers("28x", display=True)[0], fl.read_evidence(text)), "verified", text)
        self.assertNotEqual(fl.match_number(fl.read_numbers("28x", display=True)[0], fl.read_evidence("28 customers on multiple sites")), "verified")


class Planning(unittest.TestCase):
    def test_offered_by_both_planners_once_per_video(self):
        for t in ("money_flow", "price_math"):
            self.assertIn(t, mot.VALID_TEMPLATES)
            self.assertIn(f'"{t}"', mot.build_director_prompt(units(MATH)))
            self.assertIn(f"- {t}: ", d2._DESIGNS)
            self.assertEqual(reg.DEFAULT_SPECIALTY_CAPS[t], 1)
            fields = set(reg.TEMPLATE_BY_ID[t]["sample_props"])
            self.assertEqual(fields, d2._FIELDS[t])
            for key in fields & set(d2._ROW_FIELDS):
                self.assertEqual({k for r in reg.TEMPLATE_BY_ID[t]["sample_props"][key] for k in r}, d2._ROW_FIELDS[key])
        off = {"price_math": {"enabled": False}}
        self.assertNotIn("price_math", d2._allowed(off))
        self.assertNotIn('"price_math"', mot.build_director_prompt(units(MATH), template_rules=off))

    def test_samples_are_sound(self):
        for t in ("money_flow", "price_math"):
            p = reg.TEMPLATE_BY_ID[t]["sample_props"]
            self.assertEqual(fl.missing_data(t, p) or fl.chart_problem(t, p), "")

    def test_the_form_covers_every_field(self):
        src = (ROOT / "frontend/src/lib/graphicRows.js").read_text()
        for key in ("parties", "cases"):
            block = src[src.index(f"key: '{key}'"):]
            fields = set(re.findall(r"\['(\w+)',", block[:block.index("    ],\n")]))
            self.assertEqual(fields, d2._ROW_FIELDS[key])

    def test_it_stays_up_as_long_as_he_talks_and_nothing_cuts_into_it(self):
        U = [{"start": 0.0, "end": 200.0, "keep": True, "text": "x"}]
        raw = [{"template": "price_math", "start_sec": 10, "end_sec": 66, "props": {"cases": [{"revenue": 3e9, "margin": 0.2, "eps": 2.93, "multiple": 15, "price": 44}]}},
               {"template": "lower_third_stat", "start_sec": 30, "end_sec": 36, "props": {"headline": "x"}},
               {"template": "lower_third_stat", "start_sec": 80, "end_sec": 110, "props": {"headline": "x"}}]
        out = mot.normalize_and_enrich_cues(raw, U)
        self.assertEqual([(c["template"], c["duration_sec"]) for c in out], [("price_math", 56.0), ("lower_third_stat", 16.0)])
        self.assertEqual(out[0]["props"]["cases"], [{"revenue": "$3B", "margin": "20%", "eps": "$2.93", "multiple": "15x", "price": "$44"}])
        exhibit = [{"start_sec": 40, "end_sec": 47}]
        self.assertEqual(mot.normalize_and_enrich_cues(raw[:1], U, reserved_windows=exhibit), [], "half a sum is worse than none")
        self.assertLessEqual(max(reg.max_seconds(t) for t in mot.VALID_TEMPLATES), 80)
        self.assertIn("Math.min(80.0,", (ROOT / "motion_engine/src/Root.tsx").read_text())

    def plan(self, template, props, kind, lines, used=None):
        U = units(lines)
        ids = [f"u{u['uid']}" for u in U if u["keep"]][:used]

        def ask(step, prompt, images):
            return json.dumps({"read": {"candidates": [{"unit_ids": ids, "claim": "the point", "why": "w", "kind": kind, "priority": 1}]},
                               "review": {"verdicts": [{"n": 1, "verdict": "keep", "reason": ""}]}}.get(step) or
                              {"cues": [{"moment": "m1", "template": template, "label": "x", "unit_ids": ids, "props": props}]})
        # A short clip would hit the screen-time limit, which has its own tests.
        with mock.patch.object(d2, "limits", return_value=(9, 999)), mock.patch.object(mot, "detect_primary_stock_ticker", return_value=("", 0)):
            return d2.plan(U, ask=ask, sheets=lambda c: [b""], hybrid={"phase3_items": [], "reserved_windows": []}), U

    def test_v2_covers_the_whole_explanation_and_leaves_the_ok_to_him(self):
        r, U = self.plan("price_math", {"title": "t", "today": "$90", "cases": CASES, "sneaky": 1}, "target", MATH, 6)
        self.assertEqual(r["left_out"], [])
        c = r["cues"][0]
        self.assertAlmostEqual(c["end_sec"], U[5]["end"], delta=1.2)
        self.assertTrue(fl.is_held(c))
        self.assertIn("speech", c["props"])
        self.assertNotIn("sneaky", c["props"])
        r, _ = self.plan("money_flow", FLOW, "money", MONEY)
        self.assertEqual(r["cues"][0]["template"], "money_flow")

    def test_v2_refuses_a_sum_that_does_not_match(self):
        r, _ = self.plan("price_math", {"title": "t", "cases": [{**CASES[0], "multiple": "22x"}]}, "target", MATH, 6)
        self.assertEqual(r["cues"], [])
        self.assertIn("this comes to $64 a share, not $44", r["left_out"][0]["reason"])

    def test_v2_gives_an_ordinary_graphic_an_ordinary_length(self):
        r, _ = self.plan("lower_third_stat", {"headline": "$3B in revenue"}, "target", MATH, 6)
        self.assertLessEqual(r["cues"][0]["duration_sec"], d2.MAX_SEC + 0.5)


class InTheApp(unittest.TestCase):
    def setUp(self):
        import clipcutter as cc
        testing = mock.patch.dict(cc.app.config, TESTING=True)
        testing.start()
        self.addCleanup(testing.stop)
        self.cc, self.client, self.jid, self.U = cc, cc.app.test_client(), "rc_speech_sync_test", units(MATH)
        motion = {"cues": [{**cue("price_math", {"title": "t", "today": "$90", "cases": CASES}, self.U, status="planned"), "id": "math"},
                           {**cue("media_showcase", {"imagePath": "/tmp/none.png", "speech": {"focus": [1]}}, self.U, user_custom=True, speech_sig="a+"), "id": "page"}]}
        self.sql("DELETE FROM roughcut_jobs WHERE id = ?", self.jid)
        self.sql("INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, motion_json) VALUES (?, 'ready', '/tmp/x.mp4', ?, ?)",
                 self.jid, json.dumps({"units": self.U}), json.dumps(motion))
        self.addCleanup(self.sql, "DELETE FROM roughcut_jobs WHERE id = ?", self.jid)
        self.url = f"/api/roughcut/jobs/{self.jid}/motion"

    def sql(self, q, *args):
        with self.cc.with_db() as conn:
            conn.execute(q, args)
            conn.commit()

    def saved(self):
        with self.cc.with_db() as conn:
            motion = json.loads(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (self.jid,)).fetchone()[0])
        return {c["id"]: c for c in motion["cues"]}

    def test_ok_then_render_with_saved_times(self):
        job = self.client.get(f"/api/roughcut/jobs/{self.jid}").get_json()
        held = next(c for c in job.get("job", job)["motion"]["cues"] if c["id"] == "math")
        keys = [c["key"] for c in held["fact"]["claims"] if c["verdict"] != "verified"]
        self.assertEqual(len(keys), 1)
        self.assertEqual(self.client.post(self.url + "/approve", json={"cue_id": "math", "keys": keys}).status_code, 200)
        seen = {}

        def render(cues, *a, **k):
            c = next(c for c in cues if c["id"] == "math")
            seen.update(copy.deepcopy(c), saved=self.saved()["math"])
            self.assertFalse(fl.is_held(c))
            c.update(status="rendered", rendered_path="/tmp/x.mp4", render_hash=mot._cue_hash(c, k["motion_style"]))
            return cues
        with mock.patch.object(mot, "render_motion_cues_batch", render):
            self.cc._motion_render_worker(self.jid, {"math"})
        self.assertEqual(len(seen["props"]["speech"]["at"]), 2)
        self.assertEqual(seen["saved"]["props"], seen["props"])  # saved first, or the finished clip wouldn't match its plan
        self.assertEqual(self.saved()["math"]["status"], "rendered")

    def test_editing_keeps_its_length_and_times_it_again(self):
        long = {"job_id": self.jid, "cue_id": "math", "duration_sec": 40, "props": {"title": "New", "today": "$90", "cases": CASES}}
        with mock.patch.object(mot, "render_motion_cues_batch", lambda cues, *a, **k: cues):
            out = self.cc._update_roughcut_cue_sync(long)
        self.assertEqual((out["cue"]["duration_sec"], out["held"]), (40.0, True))
        self.assertIn("speech", out["cue"]["props"])

    def test_keep_an_exhibit_still(self):
        self.client.put(self.url, json={"cue_id": "page", "hold_still": True})
        c = self.saved()["page"]
        self.assertEqual((c["hold_still"], c["status"], "speech" in c["props"], "speech_sig" in c), (True, "planned", False, False))
        self.client.put(self.url, json={"cue_id": "page", "hold_still": False})
        self.assertNotIn("hold_still", self.saved()["page"])

    def test_the_studio_knows_the_look_and_longest_clip(self):
        d = self.client.get("/api/motion/studio").get_json()
        self.assertIn(d["look"], ("clean", "classic"))
        longest = {t["id"]: t["max_duration_sec"] for t in d["templates"]}
        self.assertEqual((longest["price_math"], longest["stat_hero"], longest["media_showcase"]), (75.0, 16.0, 45.0))


if __name__ == "__main__":
    unittest.main()
