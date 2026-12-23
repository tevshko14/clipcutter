"""Fact lock: only numbers and quotes Tevis said, scripted or approved may be shown."""
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cc_factlock as fl
import cc_motion as mot
import cc_motion_registry as registry
import cc_short_video as sv
import cc_shorts as sh
import cc_shorts_director as director
import cc_shorts_qa as qa


def said(text, start=0.0, end=10.0, script=""):
    return fl.Evidence([{"start": start, "end": end, "text": text}], script)


def verdict(shown, spoken, script=""):
    cue = {"template": "lower_third_stat", "start_sec": 0, "end_sec": 5, "props": {"headline": shown}}
    return fl.check_cue(cue, said(spoken, script=script))["verdict"]


def stat(prefix="", number=0, suffix="", unit="", **extra):
    return {"id": "b1", "kind": "motion", "template": "short_stat_punch", "start": 1.0, "end": 4.0,
            "props": {"prefix": prefix, "statNumber": number, "suffix": suffix, "statUnit": unit, **extra}}


class ReadingNumbers(unittest.TestCase):
    def test_ways_of_saying_the_same_number(self):
        for shown, spoken in [
            ("$118B guarantee", "a guarantee of a hundred and eighteen billion dollars"),
            ("$6.3B", "they made $6 .3 billion last quarter"),
            ("$45,000", "the price fell under $45 000 a coin"),
            ("45% growth", "could grow between 45 and 50 % next year"),
            ("$40B", "planned spend of $40 to $45 billion"),
            ("50 bps", "rates moved half a percent, or 0.5%"),
            ("+100%", "revenue doubled"),
            ("1 GW", "one gigawatt of power"),
            ("$1.2T", "a 1.2 trillion dollar company"),
        ]:
            self.assertEqual(verdict(shown, spoken), "verified", (shown, spoken))

    def test_wrong_number_or_unit_is_held(self):
        for shown, spoken in [
            ("$5T", "it was five billion dollars"),
            ("100% exposed", "one of them is exposed"),
            ("$26B", "26 % of the $28 billion"),
            ("$1,300", "it hit 1,400 dollars"),
        ]:
            self.assertEqual(verdict(shown, spoken), "blocked", (shown, spoken))
        self.assertEqual(verdict("40% margin", "margins were around 40"), "check")

    def test_names_dates_and_months_are_not_claims(self):
        for shown in ("10-Q FILING", "NVIDIA H100", "S&P 500", "Q3 FY27", "24/7 trading", "2027 M&A TARGETS",
                      "Dec 21 deadline", "3 reasons it matters", "Since 2004-2024"):
            self.assertEqual(verdict(shown, "nothing numeric here"), "verified", shown)


class GraphicChecks(unittest.TestCase):
    def test_number_is_judged_as_the_viewer_sees_it(self):
        evidence = said("they guaranteed 5 billion dollars")
        self.assertEqual(fl.check_cue(stat("$", 5, "B"), evidence, whole_video=True)["verdict"], "verified")
        self.assertEqual(fl.check_cue(stat("$", 5, "T"), evidence, whole_video=True)["verdict"], "blocked")

    def test_model_written_text_is_never_evidence(self):
        beat = {**stat("", 100, "%"), "reason": "He says 100%", "fact": {"verdict": "verified", "claims": []}}
        self.assertTrue(fl.is_held({"fact": fl.check_cue(beat, said("nothing here"), whole_video=True)}))

    def test_number_from_elsewhere_in_the_video_needs_a_look(self):
        ev = fl.Evidence([{"start": 0, "end": 5, "text": "intro words"}, {"start": 600, "end": 605, "text": "up 22%"}])
        cue = {"template": "lower_third_stat", "start_sec": 0, "end_sec": 5, "props": {"headline": "+22%"}}
        self.assertEqual(fl.check_cue(cue, ev)["verdict"], "check")
        self.assertEqual(fl.check_cue({**cue, "start_sec": 590, "end_sec": 595}, ev)["verdict"], "verified")

    def test_script_counts_anywhere(self):
        self.assertEqual(verdict("$9.78 EPS", "words", script="EPS of $9.78 for 2028"), "verified")

    def test_quotes(self):
        def quote(text, speaker):
            return {"template": "short_quote_card", "props": {"quote": text, "speaker": speaker}}
        ev = said("I think this is mispriced today", script='Noto said "we expect a million members next year" on air.')
        self.assertEqual(fl.check_cue(quote("this is mispriced", "Tevis"), ev)["verdict"], "verified")
        self.assertEqual(fl.check_cue(quote("this is totally mispriced", "Tevis"), ev)["verdict"], "blocked")
        self.assertEqual(fl.check_cue(quote("we expect a million members", "Anthony Noto"), ev)["verdict"], "verified")
        # His own words are not proof that somebody else said them.
        self.assertEqual(fl.check_cue(quote("this is mispriced", "Anthony Noto"), ev)["verdict"], "blocked")

    def test_charts_must_match_their_numbers(self):
        good = {"bars": [{"label": "A", "value": 10, "display": "$10B"}, {"label": "B", "value": 20, "display": "$20B"}]}
        self.assertEqual(fl.chart_problem("revenue_bars", good), "")
        wrong = copy.deepcopy(good)
        wrong["bars"][1]["value"] = 90
        self.assertIn("sizes", fl.chart_problem("revenue_bars", wrong))
        mixed = copy.deepcopy(good)
        mixed["bars"][1]["display"] = "20%"
        self.assertIn("mix", fl.chart_problem("revenue_bars", mixed))
        self.assertIn("110%", fl.chart_problem("portfolio_allocation", {"slices": [{"weight": 50}, {"weight": 60}]}))

    def test_every_numeric_field_is_shown_or_declared_layout(self):
        """A new numeric template field must be checked unless someone declares it layout-only."""
        def numeric(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "pricePoints":
                        continue
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        yield k, node
                    else:
                        yield from numeric(v, k)
            elif isinstance(node, list):
                for v in node:
                    yield from numeric(v, path)
        for entry in registry.TEMPLATE_REGISTRY:
            name, sample = entry["id"], entry.get("sample_props") or {}
            fields = {c["field"].split(".")[-1] for c in fl.find_claims({"template": name, "props": sample})}
            for key, node in numeric(sample):
                covered = key in fl.LAYOUT_NUMBERS or key in fields or (key == "value" and node.get("display"))
                self.assertTrue(covered, f"{name}.{key} is numeric but neither checked nor declared layout")


class Approvals(unittest.TestCase):
    def test_correct_lasts_until_the_text_changes(self):
        ev, beat, approvals = said("nothing"), stat("", 100, "%", "Exposure"), {}
        key = fl.check_cue(beat, ev)["claims"][0]["key"]
        fl.approve(beat, approvals, [key])
        self.assertEqual(fl.check_cue(beat, ev, approvals)["verdict"], "verified")
        self.assertEqual(fl.check_cue({**beat, "id": "new", "start": 9}, ev, approvals)["verdict"], "verified")
        for change in ({"statNumber": 90}, {"statUnit": "Control"}):
            changed = {**beat, "props": {**beat["props"], **change}}
            self.assertEqual(fl.check_cue(changed, ev, approvals)["verdict"], "blocked", change)

    def test_someone_elses_quote_needs_the_passage(self):
        card = {"template": "exec_quote_card", "props": {"quote": "Rates will help us.", "speaker": "Anthony Noto"}}
        key = fl.find_claims(card)[0]["key"]
        with self.assertRaises(ValueError):
            fl.approve(card, {}, [key])
        with self.assertRaises(ValueError):
            fl.approve(card, {}, [key], passage="Noto said rates may help.")
        approvals = {}
        fl.approve(card, approvals, [key], source="CNBC, Dec 3", passage="Noto: “Rates will help us,” he said.")
        self.assertEqual(approvals[key]["source"], "CNBC, Dec 3")

    def test_broken_chart_cannot_be_marked_correct(self):
        chart = {"template": "portfolio_allocation", "props": {"slices": [{"weight": 50}, {"weight": 60}]}}
        key = next(c["key"] for c in fl.find_claims(chart) if c["kind"] == "chart")
        with self.assertRaises(ValueError):
            fl.approve(chart, {}, [key])

    def test_typing_a_new_number_approves_only_that_number(self):
        before = {"template": "metric_compare", "props": {"leftValue": "77%", "rightValue": "88%"}}
        after = {"template": "metric_compare", "props": {"leftValue": "79%", "rightValue": "88%"}}
        approvals = {}
        self.assertEqual(fl.approve_edits(before, after, approvals), 1)
        states = {c["shown"]: c["verdict"] for c in fl.check_cue(after, said("nothing"), approvals)["claims"]}
        self.assertEqual(states, {"79%": "verified", "88%": "blocked"})

    def test_editing_a_label_does_not_approve_the_number_beside_it(self):
        before, after = stat("", 100, "%", headline="Old"), stat("", 100, "%", headline="New")
        self.assertEqual(fl.approve_edits(before, after, {}), 0)

    def test_empty_graphics_never_show_the_templates_sample_figures(self):
        ev = fl.Evidence([{"start": 0, "end": 5, "text": "hello"}])
        for template in ("valuation_ladder", "exec_quote_card", "earnings_scorecard", "short_stat_punch", "pip_stat_frame"):
            cue = {"template": template, "props": {"title": "Peers"}, "start": 0, "end": 5}
            fact = fl.check_cue(cue, ev)
            self.assertEqual(fact["verdict"], "blocked", template)
            with self.assertRaises(ValueError):
                fl.approve(cue, {}, [c["key"] for c in fact["claims"]])

    def test_custom_and_supplied_graphics_are_his_to_vouch_for(self):
        self.assertTrue(fl.exempt({"template": "stat_hero", "user_custom": True}))
        self.assertTrue(fl.exempt({"template": "media_showcase", "source_placement_id": "p1"}))
        self.assertFalse(fl.exempt({"template": "stat_hero"}))


def words(text):
    return [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(text.split())]


class Shorts(unittest.TestCase):
    def spec(self, *beats, spoken="revenue grew 40% this year"):
        return {"words": words(spoken), "beats": list(beats)}

    def beat(self, bid, start, end, number):
        return {**stat("", number, "%"), "id": bid, "start": start, "end": end}

    def test_held_beat_becomes_camera_at_the_same_time(self):
        spec = self.spec(self.beat("b1", 0, 5, 40), self.beat("b2", 5, 10, 100), self.beat("b3", 10, 15, 40))
        plan = sv.plan_intro_and_beats(spec, 15.0, "presenter_cutout")
        self.assertEqual([(b["kind"], b["start"], b["end"]) for b in plan["beats"]],
                         [("motion", 0, 5), ("camera", 5, 10), ("motion", 10, 15)])
        self.assertEqual([h["id"] for h in plan["held"]], ["b2"])
        self.assertEqual(sv.camera_spans(plan["beats"], 15.0), [(5, 10)])

    def test_first_held_beat_shows_him_from_the_start(self):
        spec = {**self.spec(self.beat("b1", 3.65, 8, 100), self.beat("b2", 8, 15, 40)), "banner": {"headline": "WHY IT MATTERS"}}
        self.assertEqual(sv.camera_spans(sv.plan_intro_and_beats(spec, 15.0, "split_media_top")["beats"], 15.0), [(0.0, 8)])

    def test_unverified_banner_and_hook_text_are_held(self):
        spec = {**self.spec(self.beat("b1", 4, 15, 40)), "banner": {"headline": "UP 900% TODAY"}}
        plan = sv.plan_intro_and_beats(spec, 15.0, "presenter_cutout")
        self.assertFalse(plan["banner_enabled"])
        spec["text_behind_head"] = {"enabled": True, "text": "900% GAIN"}
        self.assertFalse(sv.plan_intro_and_beats(spec, 15.0, "presenter_cutout")["tbh_enabled"])

    def test_no_transcript_means_nothing_is_verified(self):
        spec = {"beats": [self.beat("b1", 0, 15, 40)]}
        self.assertEqual(len(sv.plan_intro_and_beats(spec, 15.0, "presenter_cutout")["held"]), 1)
        self.assertEqual(sv.plan_intro_and_beats(spec, 15.0, "presenter_cutout", words=words("up 40%"))["held"], [])

    def test_only_typed_text_and_correct_approve(self):
        job = sh.create_short_job(source_kind="test", spec=self.spec(self.beat("b1", 0, 5, 100)))
        try:
            self.assertEqual(job["fact_check"]["held"], 1)
            # A director run, or a client sending its own approvals, must not approve anything.
            changed = [self.beat("b1", 0, 5, 90)]
            job = sh.patch_short_job_spec(job["id"], {"beats": changed, "fact_approvals": {"x": {}}})
            self.assertEqual(job["fact_check"]["held"], 1)
            self.assertNotIn("fact_approvals", job["spec"])
            job = sh.patch_short_job_spec(job["id"], {"beats": [self.beat("b1", 0, 5, 91)]}, typed_ids=["b1"])
            self.assertEqual(job["fact_check"]["held"], 0)
            # A new graphic with the editor's placeholder number isn't his claim yet.
            new = [self.beat("b1", 0, 5, 91), self.beat("b9", 5, 9, 77)]
            job = sh.patch_short_job_spec(job["id"], {"beats": new}, typed_ids=["b9"])
            self.assertEqual(job["fact_check"]["held"], 1)
            key = job["fact_check"]["items"]["b9"]["claims"][0]["key"]
            self.assertEqual(sh.approve_short_claims(job["id"], "b9", [key])["fact_check"]["held"], 0)
        finally:
            sh.delete_short_job(job["id"])

    def test_visual_check_fails_a_video_that_shows_an_unverified_number(self):
        spec, probe = self.spec(self.beat("b1", 0, 5, 100)), {"has_audio": True, "width": 1080, "height": 1920}
        found = [i["severity"] for i in qa._audit_short_spec_deterministically(spec, probe, [], None) if i["category"] == "unverified_fact"]
        self.assertEqual(found, ["fail"])
        left_out = qa._audit_short_spec_deterministically(spec, probe, [], None, held=[{"id": "b1"}])
        self.assertEqual([i for i in left_out if i["category"] == "unverified_fact"], [])

    def test_fallback_director_invents_nothing(self):
        for spoken in ("nothing numeric at all is said here today", "revenue grew 40% to $5 billion this year"):
            plan = director._heuristic_direct_short(ticker="MU", title="Micron", words=words(spoken), total_dur=60.0)
            spec = {"words": words(spoken), "beats": plan["beats"], "banner": plan["banner"]}
            self.assertEqual(sum(fl.is_held(b) for b in fl.lock_short_spec(spec)["beats"]), 0, spoken)

    def test_unknown_template_is_dropped_not_turned_into_a_stat(self):
        raw = [{"template": "made_up", "props": {"statNumber": 9}}, {"template": "short_stat_punch", "start": 5, "props": {}}]
        beats = director.resolve_directed_beats(raw, words("a b c d e f g h"), 20.0)
        self.assertEqual([b["template"] for b in beats], ["short_stat_punch"])

    def test_resolve_puts_the_camera_above_the_cutout(self):
        with tempfile.TemporaryDirectory() as d:
            files = {n: Path(d) / f"{n}.mov" for n in ("base", "cutout", "cam", "caps")}
            for f in files.values():
                f.write_bytes(b"x")
            xml = Path(sh.export_short_fcpxml(
                base_video_path=files["base"], duration_sec=10, out_fcpxml=Path(d) / "t.fcpxml",
                v3_presenter_mov=files["cutout"], v3_captions_mov=files["caps"],
                camera_clips=[{"file_path": str(files["cam"]), "start": 2, "end": 5, "name": "Full-screen camera"}],
            )).read_text()
        lanes = {n: int(l) for n, l in re.findall(r'asset-clip name="([^"]+)" ref="\w+" lane="(\d+)"', xml)}
        self.assertLess(lanes["Virtual Green Screen Presenter"], lanes["Full-screen camera"])
        self.assertLess(lanes["Full-screen camera"], lanes["WhisperX Kinetic Captions"])


class RoundedOutLoud(unittest.TestCase):
    def verdict(self, shown, said, script=""):
        cue = {"template": "lower_third_stat", "start_sec": 0, "end_sec": 5, "props": {"headline": shown}}
        return fl.check_cue(cue, fl.Evidence([{"start": 0, "end": 9, "text": said}], script))

    def test_the_way_people_round_is_the_same_number(self):
        for shown, said in (("34.4% of revenue", "would roughly account for 34% of revenue"), ("$1.94M fine", "nearly $2 million in fines"),
                            ("$14.3B in debt", "about 14 billion dollars"), ("$798.2B revenue", "roughly $800 billion"), ("38.7% margin", "it went from 38.7 to 37.8"), ("28.4x sales", "28 times sales")):
            self.assertEqual(self.verdict(shown, said)["verdict"], "verified", shown)

    def test_a_different_number_is_not(self):
        for shown, said in (("36% of revenue", "34% of revenue"), ("$1.6B deal", "a $2 billion deal"), ("3.4% yield", "a 3% yield"),
                            ("$34.4M", "34% of revenue"), ("34.6%", "34%"), ("99.3% owned", "100% owned"), ("$780B revenue", "$800 billion")):
            self.assertIn(self.verdict(shown, said)["verdict"], fl.HELD, shown)

    def test_it_says_what_he_said_and_what_the_script_says(self):
        claim = self.verdict("$2.17B Nebius Investment", "a $2 billion investment", "They have $2.1B invested in Nebius.")["claims"][0]
        self.assertEqual((claim["you_said"], claim["script_says"], claim["new_text"]), ("$2 billion", "$2.1B", "$2B Nebius Investment"))

    def test_it_never_offers_a_number_about_something_else(self):
        for shown, said, script in (("$900B Investment", "a $2 billion investment", ""), ("38.7% cash conversion", "receivables grew 41% this year", ""),
                                    ("Robinhood (HOOD) 35%", "I added to it", "That would mean about 33% downside. If Robinhood meets expectations")):
            claim = self.verdict(shown, said, script)["claims"][0]
            self.assertFalse({"you_said", "script_says", "change_to", "new_text"} & set(claim), (shown, claim))
        script_only = self.verdict("Nvidia swing of $500B", "what a day", "Nvidia had a swing of $518B")["claims"][0]
        self.assertEqual((script_only["script_says"], script_only.get("change_to")), ("$518B", None), "he didn't say it, so it isn't how he said it")

    def test_a_number_is_changed_wherever_it_is_kept(self):
        self.assertEqual(fl.with_text({"parties": [{"gives": "$2.4B loan"}]}, "parties[0].gives", "$2B loan"), {"parties": [{"gives": "$2B loan"}]})
        self.assertEqual(fl.with_text({"statNumber": 34.4, "suffix": "%"}, "statNumber", "40%"), {"statNumber": 40, "prefix": "", "suffix": "%", "decimals": 0})
        self.assertEqual(fl.with_text({"bars": [{"display": "$4B", "value": 40}]}, "bars[0].display", "$5B"), {"bars": [{"display": "$5B", "value": 50}]})


class LongForm(unittest.TestCase):
    def cue(self, cid, headline, **extra):
        return {"id": cid, "enabled": True, "template": "lower_third_stat", "start_sec": 1, "end_sec": 5,
                "props": {"headline": headline}, **extra}

    def test_a_graphic_to_check_is_made_and_only_an_empty_one_is_left_out(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            done = {"rendered_path": f.name, "status": "rendered", "duration_sec": 4, "native_duration_sec": 4}
            cues = [self.cue("good", "Up 40%", **done), self.cue("bad", "Up 900%", **done),
                    self.cue("mine", "Up 900%", user_custom=True, **done), {**self.cue("empty", "", **done), "template": "stat_hero"}]
            mot.check_cue_facts(cues, [{"start": 0, "end": 6, "text": "it is up 40%"}])
            self.assertEqual([p["id"] for p in mot.motion_cues_to_visual_placements(cues)], ["good", "bad", "mine"])
            self.assertEqual(fl.notes(cues), "1 graphic has something to check · 1 graphic left out: nothing to show yet")
            raw = {"id": "slide", "start_sec": 1, "end_sec": 5}
            self.assertFalse(mot.should_suppress_raw_phase3_placement(raw, "upgrade_motion", [cues[3]]))
            self.assertTrue(mot.should_suppress_raw_phase3_placement(raw, "upgrade_motion", [cues[0]]))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mot, "_build_remotion_runtime") as started:
            mot.render_motion_cues_batch([cues[3]], Path(d))
            started.assert_not_called()

    def test_cut_words_are_not_evidence(self):
        cues = [self.cue("a", "Up 40%")]
        units = [{"start": 0, "end": 3, "text": "up 40%", "keep": False}, {"start": 3, "end": 6, "text": "hello", "keep": True}]
        mot.check_cue_facts(cues, units)
        self.assertTrue(fl.is_held(cues[0]))

    def test_exhibit_titles_never_show_editor_notes(self):
        for name, note, title in [
            ("08_UBS_Execution_Excerpt.png", "Supplied UBS quote graphic, not original transcript screenshot.", "UBS Execution Excerpt"),
            ("15b_NVIDIA_Relationship.png", "", "NVIDIA Relationship"),
            ("05_No_Misstatements.png", "Original 10Q, page 39.", "No Misstatements"),
            ("02_2027_CapEx.png", "", "2027 CapEx"),
        ]:
            self.assertEqual(mot._clean_exhibit_caption(name, note, ""), title)
        items = [{"placement_id": "p1", "note": "Original 10Q, page 39.", "caption": "No Misstatements"}]
        old = {"source_placement_id": "p1", "props": {"headline": "Original 10Q, page 39."}, "status": "rendered"}
        typed = {"source_placement_id": "p1", "props": {"headline": "My own title"}, "status": "rendered"}
        self.assertEqual(mot.fix_exhibit_headlines([old, typed], items), 1)
        self.assertEqual((old["props"]["headline"], old["status"]), ("No Misstatements", "planned"))
        self.assertEqual(typed["props"]["headline"], "My own title")


class LongFormEndpoints(unittest.TestCase):
    def setUp(self):
        import clipcutter as cc
        testing = mock.patch.dict(cc.app.config, TESTING=True)
        testing.start()
        self.addCleanup(testing.stop)
        self.cc, self.client, self.jid = cc, cc.app.test_client(), "rc_factlock_test"
        cue = lambda cid, **c: {"id": cid, "enabled": True, "start_sec": 1, "end_sec": 5, "duration_sec": 4, **c}
        motion = {"cues": [
            cue("num", template="lower_third_stat", props={"headline": "Up 900%"}),
            cue("theirs", template="exec_quote_card", props={"quote": "Five percent is a hard cap", "speaker": "Tom Lee"}),
            cue("fine", template="lower_third_stat", props={"headline": "Up 40%"}),
        ]}
        analysis = {"units": [{"id": "u1", "start": 0, "end": 6, "text": "it is up 40%", "keep": True}]}
        with cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (self.jid,))
            conn.execute("INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, motion_json) VALUES (?, 'ready', '/tmp/x.mp4', ?, ?)",
                         (self.jid, json.dumps(analysis), json.dumps(motion)))
            conn.commit()

    def tearDown(self):
        with self.cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (self.jid,))
            conn.commit()

    def stored(self):
        with self.cc.with_db() as conn:
            return json.loads(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (self.jid,)).fetchone()[0])

    def cues(self, motion):
        return {c["id"]: c for c in motion["cues"]}

    def approve(self, cue, **extra):
        keys = [c["key"] for c in cue["fact"]["claims"]]
        return self.client.post(f"/api/roughcut/jobs/{self.jid}/motion/approve", json={"cue_id": cue["id"], "keys": keys, **extra})

    def test_correct_and_sources(self):
        job = self.client.get(f"/api/roughcut/jobs/{self.jid}").get_json()
        cues = self.cues(job.get("job", job)["motion"])
        self.assertEqual({k: fl.is_held(c) for k, c in cues.items()}, {"num": True, "theirs": True, "fine": False})
        self.assertFalse(fl.is_held(self.cues(self.approve(cues["num"]).get_json()["motion"])["num"]))
        self.assertEqual(self.approve(cues["theirs"]).status_code, 400)
        self.assertEqual(self.approve(cues["theirs"], passage="He never said it").status_code, 400)
        done = self.approve(cues["theirs"], passage="Lee: five percent is a hard cap.", source="Interview").get_json()["motion"]
        self.assertFalse(fl.is_held(self.cues(done)["theirs"]))
        stored = self.stored()
        self.assertEqual(len(stored["fact_approvals"]), 2)
        self.assertTrue(all("fact" not in c for c in stored["cues"]), "verdicts are worked out fresh, never stored")

    def test_changing_an_approved_number_holds_it_again(self):
        job = self.client.get(f"/api/roughcut/jobs/{self.jid}").get_json()
        cue = self.cues(job.get("job", job)["motion"])["num"]
        self.approve(cue)
        motion = self.stored()
        self.cues(motion)["num"]["props"]["headline"] = "Up 950%"  # e.g. the AI director rewrote it
        with self.cc.with_db() as conn:
            conn.execute("UPDATE roughcut_jobs SET motion_json = ? WHERE id = ?", (json.dumps(motion), self.jid))
            conn.commit()
        job = self.client.get(f"/api/roughcut/jobs/{self.jid}").get_json()
        self.assertTrue(fl.is_held(self.cues(job.get("job", job)["motion"])["num"]))

    def put(self, **cue):
        motion = self.stored()
        motion["cues"].append({"id": "x", "enabled": True, "start_sec": 1, "end_sec": 5, "duration_sec": 4, "status": "rendered", **cue})
        with self.cc.with_db() as conn:
            units = [{"id": "u1", "start": 0, "end": 6, "text": "trading is up 40%", "keep": True}]
            conn.execute("UPDATE roughcut_jobs SET motion_json = ?, analysis_json = ? WHERE id = ?", (json.dumps(motion), json.dumps({"units": units}), self.jid))
            conn.commit()

    def settle(self, how, cue="x"):
        res = self.client.post(f"/api/roughcut/jobs/{self.jid}/motion/approve", json={"cue_id": cue, how: True})
        return self.cues(res.get_json()["motion"])[cue] if res.status_code == 200 else res.get_json()

    def test_one_answer_changes_or_keeps_everything_on_a_graphic(self):
        self.put(template="lower_third_stat", props={"headline": "Trading up 43%"})
        job = self.client.get(f"/api/roughcut/jobs/{self.jid}").get_json()
        claim = self.cues(job.get("job", job)["motion"])["x"]["fact"]["claims"][0]
        self.assertEqual((claim["you_said"], claim["change_to"], claim["new_text"]), ("40%", "40%", "Trading up 40%"))
        cue = self.settle("as_said")
        self.assertEqual((cue["props"]["headline"], cue["status"], fl.is_held(cue)), ("Trading up 40%", "planned", False))
        self.assertIn("error", self.settle("as_said"), "nothing left to change")
        self.assertFalse(fl.is_held(self.settle("keep", "num")))
        self.assertTrue(fl.is_held(self.settle("keep", "theirs")), "someone else's quote still needs its source")

    def test_typed_edit_counts_and_a_graphic_to_check_can_be_rendered(self):
        url = f"/api/roughcut/jobs/{self.jid}/motion"
        self.put(template="stat_hero", props={"label": "Revenue"})
        with mock.patch.object(self.cc.threading, "Thread") as thread, mock.patch.object(self.cc.mot, "find_motion_engine_dir", return_value=Path("/tmp")):
            self.assertEqual(self.client.post(url + "/render", json={"cue_id": "x"}).status_code, 400)
            thread.assert_not_called()
            self.assertEqual(self.client.post(url + "/render", json={"cue_id": "num"}).status_code, 200)
            thread.assert_called_once()
        self.addCleanup(self.cc._motion_render_state.pop, self.jid, None)
        res = self.client.put(url, json={"cue_id": "num", "props": {"headline": "Up 90%"}}).get_json()
        self.assertFalse(fl.is_held(self.cues(res["motion"])["num"]))


if __name__ == "__main__":
    unittest.main()
