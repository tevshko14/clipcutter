"""Cleaning made-up numbers and quotes off Shorts. No AI is called and nothing real renders here."""
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_db
import cc_factlock as factlock
import cc_short_cleanup as cl
import cc_short_video as sv
import cc_shorts as sh
import clipcutter as cc

BASE = "http://127.0.0.1:5557"
SAID = ("Margins went from 60 percent to 70 percent this year. The question is, why should I hold the stock when margins have peaked? "
        "The target was 350 on Monday. Revenue was $20 billion. It fell 6 of the last 10 times.")


def words_of(text, start=0.0, each=0.4):
    return [{"word": w, "start": round(start + i * each, 2), "end": round(start + i * each + 0.35, 2)} for i, w in enumerate(text.split())]


def beat(id_, start, template, **props):
    return {"id": id_, "kind": "motion", "start": start, "end": start + 5.0, "template": template, "props": props}


QUOTE = beat("q", 4.0, "short_quote_card", quote="Why hold the stock if margins have peaked?", speaker="Tom Lee", role="CEO", kicker="TOM LEE")
SLIDER = beat("s", 10.0, "short_slider_reveal", leftTitle="LAST YEAR", leftValue="60%", rightTitle="NOW", rightValue="70%", verdict="Best in 45 quarters")
STAT = beat("n", 16.0, "short_stat_punch", statNumber=93, suffix="%", statUnit="Of buyers", headline="Demand")
UNIT = beat("u", 22.0, "short_stat_punch", statNumber=350, prefix="$", statUnit="Target", headline="Wall Street")
FINE = beat("f", 28.0, "short_stat_punch", statNumber=20, prefix="$", suffix="B", statUnit="Revenue", headline="Quarter")


class ShortCleanup(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.root / "clipcutter.db"))
        for name in ("SHORTS_OUT_DIR", "SHORTS_CACHE_DIR"):
            self.enterContext(patch.object(sh, name, self.root / name))
        cc_db.init_db()
        self.trashed = []
        self.enterContext(patch.object(cc, "_trash_file", side_effect=lambda p: (self.trashed.append(Path(p).name), Path(p).unlink())[0]))
        cl._RUN.update(running=False, stop=False, todo=[], now="", done=[], failed=[], skipped=[])
        self.web = cc.app.test_client()

    def short(self, *beats, said=SAID, made=True, kind="clip", source="c1", **spec):
        spec = {"source_video": "/x/show.mp4", "segments": [{"start": 100, "end": 140}], "duration_est_sec": 40, "words": words_of(said), "beats": json.loads(json.dumps(beats)), **spec}
        sid = sh.create_short_job(source_kind=kind, source_id=source, title="Margins", ticker="NVDA", spec=spec, lifecycle_stage="active")["id"]
        if made:
            sh.SHORTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
            mp4 = sh.SHORTS_OUT_DIR / f"NVDA_Margins_{sid[-4:]}.mp4"
            mp4.write_text("old video")
            sh.update_short_job(sid, status="ready", output_mp4_path=str(mp4), render_meta={"elapsed_sec": 100})
        return sid

    def plan(self, *beats, **kw):
        found = cl.plan(sh.get_short_job(self.short(*beats, **kw)))
        return {c["id"]: c for c in (found or {"changes": []})["changes"]}

    def render(self, fail=False, seen=None):
        """Stands in for the real video maker, which is where the new file's name is decided."""
        def compose(spec, out, **_):
            if seen is not None:
                seen.append(spec)
            if fail:
                raise RuntimeError("no disk space")
            Path(out).write_text("new video")
            return {"file_size_mb": 1, "elapsed_sec": 1, "duration_sec": 40, "held": []}
        self.enterContext(patch.object(sv, "compose_vertical_short", side_effect=compose))
        self.enterContext(patch.object(sh, "export_short_fcpxml", return_value=""))
        qa = self.enterContext(patch("cc_shorts_qa.run_short_visual_qa", return_value={"issues": []}))
        return qa

    def signs(self, sid):
        return {c["id"]: c["sign"] for c in cl.plan(sh.get_short_job(sid))["changes"]}

    def call(self, method, url, **body):
        return self.web.open(url, method=method, json=body or None, base_url=BASE, headers={"Origin": BASE})

    # ---------- What it decides ----------

    def test_each_graphic_gets_the_smallest_fix_that_makes_it_true(self):
        got = self.plan(QUOTE, SLIDER, STAT, UNIT, FINE)
        self.assertEqual({k: v["kind"] for k, v in got.items()}, {"q": "words", "s": "trim", "n": "off", "u": "confirm"})
        self.assertEqual(got["q"]["props"]["quote"], "The question is, why should I hold the stock when margins have peaked?")
        self.assertEqual((got["q"]["props"]["speaker"], got["q"]["props"]["kicker"]), ("Tevis", ""))
        self.assertEqual((got["s"]["props"]["verdict"], got["s"]["props"]["rightValue"]), ("", "70%"))

    def test_the_same_sentence_is_used_once(self):
        got = self.plan(QUOTE, {**json.loads(json.dumps(QUOTE)), "id": "q2", "start": 5.0})
        self.assertEqual(sorted(c["kind"] for c in got.values()), ["off", "words"])

    def test_words_he_read_out_for_someone_else_are_a_question(self):
        said = "Elon said if we only grow eighty percent that is a disappointment"
        card = beat("q", 0.0, "short_quote_card", quote="if we only grow eighty percent that is a disappointment", speaker="Elon Musk")
        self.assertEqual(self.plan(card, said=said)["q"]["kind"], "ask")

    def test_a_round_hundred_percent_is_never_just_confirmed(self):
        got = self.plan(beat("n", 5.0, "short_stat_punch", statNumber=100, suffix="%", statUnit="Upside", headline="x"), said="There are 100 companies doing this today.")
        self.assertEqual(got["n"]["kind"], "off")

    def test_counting_occasions_is_not_a_multiple(self):
        self.assertEqual([n[1] for n in factlock.read_numbers("6 of 10 times")], [n[1] for n in factlock.read_numbers("6 of 10")])
        self.assertEqual(factlock.read_numbers("up 10 times")[0][1], "x")

    def test_a_missing_the_or_capital_letter_is_still_his_sentence(self):
        own = lambda q: beat("q", 0.0, "short_quote_card", quote=q, speaker="Tevis")
        self.assertEqual(self.plan(own("The main assumption behind my view is rates."), said="main assumption behind my view is rates."), {})
        got = self.plan(own("That made the deal too rich for them."), said="It ran up. and that made the deal a bit too rich.")
        self.assertEqual(got["q"]["props"]["quote"], "That made the deal a bit too rich.")
        got = self.plan(own("Management hides everything from investors."), said="They paid. still hides everything from investors.")
        self.assertEqual(got["q"]["kind"], "off", "the tail of a sentence is not a quote")

    def test_script_and_nearby_words_count_and_far_ones_ask(self):
        units = [{"start": 80, "end": 90, "text": "They have 93% of buyers.", "keep": True}, {"start": 900, "end": 910, "text": "It was 41% there.", "keep": True}]
        with cc_db.with_db() as conn:
            conn.execute("INSERT INTO roughcut_jobs (id, video_path, script_text, analysis_json) VALUES ('rc', '/x', 'We expect 77% growth.', ?)", (json.dumps({"units": units}),))
            conn.commit()
        card = lambda i, n: beat(i, 5.0, "short_stat_punch", statNumber=n, suffix="%", statUnit="x", headline="x")
        sid = self.short(card("near", 93), card("script", 77), card("far", 41), card("none", 12), kind="roughcut", source="rc")
        items = sh.get_short_job(sid)["fact_check"]["items"]
        self.assertEqual({k: v["verdict"] for k, v in items.items() if k != "banner" and k != "text_behind_head"},
                         {"near": "verified", "script": "verified", "far": "check", "none": "blocked"})
        self.assertNotIn("source_text", sh.get_short_job(sid)["spec"])

    def test_new_shorts_are_fixed_but_nothing_is_taken_off(self):
        beats = json.loads(json.dumps([QUOTE, SLIDER, STAT, {**QUOTE, "id": "mine", "start": 5.0, "user_edited": True}]))
        spec = {"segments": []}
        self.assertEqual(cl.tidy_new_plan(beats, spec, words_of(SAID)), 2)
        self.assertEqual((beats[0]["props"]["speaker"], beats[1]["props"]["verdict"]), ("Tevis", ""))
        self.assertEqual((beats[2]["kind"], beats[3]["props"]["speaker"]), ("motion", "Tom Lee"))

    # ---------- Making the new versions ----------

    def test_the_old_video_stays_until_he_picks(self):
        seen = []
        qa = self.render(seen=seen)
        sid = self.short(QUOTE, SLIDER, STAT, UNIT, FINE)
        old = Path(sh.get_short_job(sid)["output_mp4_path"])
        self.assertTrue(cl.apply_and_render(sid, {}, self.signs(sid)))
        job = sh.get_short_job(sid)
        self.assertEqual((old.read_text(), Path(job["output_mp4_path"]).read_text()), ("old video", "new video"))
        self.assertFalse(qa.call_args.kwargs["use_vision"], "the picture check is an AI call")
        self.assertEqual(job["fact_check"]["held"], 0)
        kinds = {b["id"]: b["kind"] for b in job["spec"]["beats"]}
        self.assertEqual(kinds, {"q": "motion", "s": "motion", "n": "camera", "u": "motion", "f": "motion"})
        self.assertNotIn("source_text", job["spec"])
        planned = sv.plan_intro_and_beats(seen[0], 40.0, "presenter_cutout")
        self.assertEqual(([b["kind"] for b in planned["beats"]].count("camera"), planned["held"]), (1, []))
        # Making it again while both exist still leaves the old one alone.
        sh.render_short_job_sync(sid)
        self.assertEqual(old.read_text(), "old video")

        with self.call("GET", f"/api/shorts/jobs/{sid}/version") as old_video:
            self.assertEqual(old_video.data, b"old video")
        self.assertEqual(self.call("POST", f"/api/shorts/jobs/{sid}/version", keep="new").status_code, 200)
        self.assertEqual((self.trashed, Path(job["output_mp4_path"]).read_text()), ([old.name], "new video"))
        self.assertEqual(self.call("POST", f"/api/shorts/jobs/{sid}/version", keep="old").status_code, 404)

    def test_going_back_restores_everything(self):
        self.render()
        sid = self.short(QUOTE, STAT)
        before = sh.get_short_job(sid)
        cl.apply_and_render(sid, {}, self.signs(sid), edited=True)
        new = Path(sh.get_short_job(sid)["output_mp4_path"]).name
        res = self.call("POST", f"/api/shorts/jobs/{sid}/version", keep="old").get_json()
        self.assertTrue(res["edited"])
        for key in ("spec", "output_mp4_path", "status", "render_meta"):
            self.assertEqual(res["job"][key], before[key], key)
        self.assertEqual(self.trashed, [new, new.replace(".mp4", ".srt")])
        self.assertEqual(cl.waiting(), [])

    def test_his_answers_are_followed(self):
        self.render()
        sid = self.short(QUOTE, SLIDER, STAT, UNIT)
        cl.apply_and_render(sid, {"s": "keep", "n": "keep", "u": "off", "q": "keep"}, self.signs(sid))
        job = sh.get_short_job(sid)
        by_id = {b["id"]: b for b in job["spec"]["beats"]}
        self.assertEqual((by_id["s"]["props"]["verdict"], by_id["n"]["kind"], by_id["u"]["kind"]), ("Best in 45 quarters", "motion", "camera"))
        self.assertEqual(by_id["q"]["props"]["speaker"], "Tevis", "a quote with no source can't be kept")
        self.assertEqual(job["fact_check"]["held"], 0)

    def test_a_failed_video_or_a_restart_brings_the_old_one_back(self):
        self.render(fail=True)
        sid = self.short(QUOTE, STAT)
        before = sh.get_short_job(sid)
        with self.assertRaises(RuntimeError):
            cl.apply_and_render(sid, {}, self.signs(sid))
        after = sh.get_short_job(sid)
        self.assertEqual((after["status"], after["spec"], after["output_mp4_path"]), ("ready", before["spec"], before["output_mp4_path"]))
        self.assertTrue(cl._begin(sid, {}, self.signs(sid), False))
        cc_db.init_db()
        self.assertEqual(cl.recover(), 1)
        after = sh.get_short_job(sid)
        self.assertEqual((after["status"], after["error_text"], after["spec"]), ("ready", before["error_text"], before["spec"]))

    def test_fixes_made_while_it_renders_do_not_stop_the_old_one_coming_back(self):
        self.render(fail=True)
        sid = self.short(QUOTE, STAT)
        before = sh.get_short_job(sid)
        with patch.object(sh, "finish_cuts", side_effect=lambda job: {**job, "spec": {**job["spec"], "cuts_finished": "x"}}):
            with self.assertRaises(RuntimeError):
                cl.apply_and_render(sid, {}, self.signs(sid))
        self.assertEqual(sh.get_short_job(sid)["spec"], before["spec"])

    def test_a_short_that_changed_since_the_list_is_left_alone(self):
        self.render()
        sid = self.short(QUOTE, STAT)
        signs = self.signs(sid)
        sh.patch_short_job_spec(sid, {"beats": [STAT]})
        self.assertFalse(cl.apply_and_render(sid, {}, signs))
        self.assertEqual(sh.get_short_job(sid)["status"], "ready")

    def test_the_list_and_a_whole_run(self):
        self.render()
        a, b = self.short(QUOTE), self.short(STAT)
        self.short(FINE)
        self.short(STAT, made=False)
        listed = self.call("GET", "/api/shorts/cleanup").get_json()["shorts"]
        self.assertEqual({s["id"] for s in listed}, {a, b})
        self.assertEqual(self.call("POST", "/api/shorts/cleanup", shorts=[{"id": a, "choices": {"q": "nonsense"}}]).status_code, 400)
        body = [{"id": s["id"], "choices": {}, "signs": {c["id"]: c["sign"] for c in s["changes"]}} for s in listed]
        self.assertEqual(self.call("POST", "/api/shorts/cleanup", shorts=body).status_code, 200)
        for _ in range(300):
            if not cl.progress()["running"]:
                break
            time.sleep(0.01)
        self.assertEqual((sorted(cl.progress()["done"]), cl.progress()["failed"]), (sorted([a, b]), []))
        after = self.call("GET", "/api/shorts/cleanup").get_json()
        self.assertEqual((sorted(after["waiting"]), after["shorts"]), (sorted([a, b]), []))
        # Posting one settles it; deleting one forgets it.
        self.assertEqual(self.call("PUT", f"/api/shorts/jobs/{a}", lifecycle_stage="posted").status_code, 200)
        self.assertEqual(len(self.trashed), 1)
        self.call("DELETE", f"/api/shorts/jobs/{b}")
        self.assertEqual(cl.waiting(), [])


if __name__ == "__main__":
    unittest.main()
