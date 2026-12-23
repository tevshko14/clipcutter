"""Draft Shorts from the clips marked on a livestream. No AI, YouTube or voice model is ever called here."""
import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import cc_config
import cc_db
import cc_live_shorts as ls
import cc_short_ideas as ideas
import cc_shorts as sh
import cc_tidy
import cc_voice_id as voice
import clipcutter as cc

BASE = "http://127.0.0.1:5557"


def marks(*items):
    return [{"id": f"c{i}", "note": n, "start_seconds": a, "end_seconds": b} for i, (n, a, b) in enumerate(items)]


def names(clips):
    return ["+".join(c["note"] for c in g) for g in ls.groups(clips)]


def spoken(text, start=0.0, me=True, pace=0.3):
    ws = [{"word": w, "start": round(start + i * pace, 3), "end": round(start + i * pace + pace - 0.04, 3)} for i, w in enumerate(text.split())]
    return {"words": ws, "text": text, "start": ws[0]["start"], "end": ws[-1]["end"], "me": me}


def script(*parts):
    """[(text, me)] one after another with half a second between."""
    out, at = [], 0.0
    for text, me in parts:
        out.append(spoken(text, at, me, pace=0.42))
        at = out[-1]["end"] + 0.5
    return out


def heard(said, segments):
    words = [w for l in said for w in l["words"]]
    return " ".join(w["word"] for w in sh.remap_words_for_segments(words, segments))


class Groups(unittest.TestCase):
    def test_his_real_marks(self):
        self.assertEqual(names(marks(("ant valuation", 217, 517), ("ant 2", 465, 765), ("ant 3", 636, 936), ("cyber", 1301, 1601), ("ant long or short", 1422, 1722),
                                     ("ant short 2", 1548, 1848), ("nvda 1", 2129, 2429), ("nvda 2", 2313, 2613), ("nvda 3", 2531, 2831), ("mu", 2863, 3163))),
                         ["ant valuation+ant 2+ant 3", "cyber", "ant long or short+ant short 2", "nvda 1+nvda 2+nvda 3", "mu"])

    def test_typos_and_short_names(self):
        for a, b in (("openAI ads", "oai Ads2"), ("chinese bots", "chinesebots2"), ("circular", "circ2"), ("dario letter", "leter2"), ("buying bmnr?", "bmnr-cont"), ("why rate cuts in 27", "rate cuts 2")):
            self.assertEqual(names(marks((a, 0, 300), (b, 200, 500))), [f"{a}+{b}"])

    def test_different_topics_stay_apart_even_when_they_overlap(self):
        for a, b in (("nvda", "nbis"), ("amzn", "amd 2"), ("nvda q3", "sofi q3"), ("figr and rates", "figure"), ("rklb", "elon")):
            self.assertEqual(len(ls.groups(marks((a, 0, 300), (b, 200, 500)))), 2, (a, b))

    def test_same_name_an_hour_later_is_another_conversation(self):
        self.assertEqual(len(ls.groups(marks(("nvda", 0, 300), ("nvda", 1795, 2095)))), 2)

    def test_a_long_chain_is_split_before_it_gets_too_long(self):
        for g in ls.groups(marks(*[(f"meta{i or ''}", i * 200, i * 200 + 300) for i in range(9)])):
            self.assertLessEqual(g[-1]["end_seconds"] - g[0]["start_seconds"], ls.MAX_GROUP_SEC)


class Joining(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        d = Path(cls.tmp.name)
        rng = np.random.default_rng(4)  # speech-like: noise whose loudness keeps changing
        sound = rng.normal(0, 0.2, 40 * 8000) * np.repeat(rng.uniform(0.1, 1, 400), 800)
        raw = d / "s.f32"
        raw.write_bytes(sound.astype("float32").tobytes())
        for name, a, n in (("a", 0, 20), ("b", 11.3, 20), ("c", 12, 5)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", "8000", "-ac", "1", "-ss", str(a), "-t", str(n), "-i", str(raw), "-f", "lavfi", "-i",
                            f"color=c=red:s=160x90:r=30:d={n}", "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(d / f"{name}.mp4")], check=True)
        cls.dir = d

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def clip(self, name, start, end):
        return {"note": name, "start_seconds": start, "end_seconds": end, "raw_file": str(self.dir / f"{name}.mp4"), "export_file": ""}

    def test_overlaps_are_lined_up_by_sound_and_nothing_plays_twice(self):
        clips = [self.clip("a", 100, 120), self.clip("b", 111, 131), self.clip("c", 112, 117)]  # b really starts at 11.3, not 11
        parts = ls.pieces(clips)
        self.assertEqual(len(parts), 2)  # c has nothing new in it
        (_, a0, a1), (_, b0, b1) = parts
        self.assertAlmostEqual(a1 - b0, 11.3, delta=0.06)
        out = ls.join(clips, self.dir / "joined")
        self.assertAlmostEqual(cc_tidy.seconds_long(out), 31.3, delta=0.3)
        self.assertEqual(ls.join(clips, self.dir / "joined"), out)
        self.assertEqual([f.name for f in (self.dir / "joined").iterdir()], [Path(out).name])

    def test_one_clip_is_used_as_it_is_and_a_missing_one_is_named(self):
        self.assertEqual(ls.join([self.clip("a", 0, 20)], self.dir / "j2"), str(self.dir / "a.mp4"))
        with self.assertRaisesRegex(FileNotFoundError, "gone"):
            ls.join([self.clip("gone", 0, 20)], self.dir / "j2")

    def test_the_preview_is_the_cut_on_his_side(self):
        out = ls.preview(str(self.dir / "a.mp4"), [{"start": 10, "end": 12}, {"start": 1, "end": 2.5}], "right", self.dir / "p.mp4")
        self.assertAlmostEqual(cc_tidy.seconds_long(out), 3.5, delta=0.15)
        self.assertEqual(ls.preview(str(self.dir / "none.mp4"), [{"start": 0, "end": 1}], "auto", self.dir / "q.mp4"), "")


class Voices(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        self.me, self.roy = (v / np.linalg.norm(v) for v in np.abs(rng.normal(size=(2, 256))))
        self.say = lambda v, n: (lambda x: x / np.linalg.norm(x, axis=1, keepdims=True))(v + rng.normal(0, 0.02, (n, 256)))

    def test_two_voices_and_silence(self):
        e = np.concatenate([self.say(self.me, 40), self.say(self.roy, 40), self.say(self.me, 30)])
        talking = np.ones(110, bool)
        talking[10:14] = False
        self.assertEqual(voice.is_me(e, self.me, talking).tolist(), [True] * 40 + [False] * 40 + [True] * 30)

    def test_one_person_is_not_split_in_two(self):
        self.assertTrue(voice.is_me(self.say(self.me, 60), self.me, np.ones(60, bool)).all())
        self.assertFalse(voice.is_me(self.say(self.roy, 60), self.me, np.ones(60, bool)).any())

    def test_lines_are_split_where_the_speaker_changes(self):
        text = "And that is why I like it. Yeah I agree with you completely on that one there my friend. So the stock is cheap today."
        words = spoken(text)["words"]
        cut = [w["word"] for w in words].index("Yeah")
        t = np.arange(0, words[-1]["end"], 0.1)
        said = ls.lines(words, (t, (t < words[cut]["start"]) | (t > words[cut + 11]["start"])))
        self.assertEqual([l["me"] for l in said], [True, False, True])
        self.assertEqual(" ".join(l["text"] for l in said), text)
        self.assertEqual({l["me"] for l in ls.lines(words, None)}, {None})

    def test_not_installed_means_unknown_not_broken(self):
        with patch.object(voice, "my_voice", side_effect=RuntimeError("no")):
            self.assertIsNone(voice.who("x.mp4"))


class Cutting(unittest.TestCase):
    LONG = "I think the valuation is stretched because growth has to stay above ninety percent for the next three years or the whole case falls apart quickly"

    def setUp(self):
        self.said = script((f"Yeah, so {self.LONG}.", True), ("What about the index though?", False), (f"On Monday the index has to buy it. {self.LONG}, and that is selling pressure.", True),
                           ("I would not chase it here at all.", True))

    def ask(self, *answers):
        self.prompts, left = [], list(answers)

        def fake(prompt):
            self.prompts.append(prompt)
            return left.pop(0), "test"
        return fake

    def test_his_words_in_the_new_order(self):
        cut = [{"line": 2, "say": self.said[2]["text"]}, {"line": 0, "say": self.LONG + "."}, {"line": 3, "say": self.said[3]["text"]}]
        got = ls.write(self.said, ["ant"], asker=self.ask({"title": "T", "cut": cut}))
        self.assertEqual(heard(self.said, got["segments"]), f"{self.said[2]['text']} {self.LONG}. {self.said[3]['text']}")
        self.assertGreater(got["segments"][0]["start"], got["segments"][1]["start"])

    def test_invented_words_and_other_people_never_get_in(self):
        cut = [{"line": 2, "say": self.said[2]["text"] + " This will crash to zero"}, {"line": 1, "say": "What about the index though?"}, {"line": 0, "say": "Buy my course right now everyone"},
               {"line": 3, "say": self.said[3]["text"]}, {"line": 99, "say": "x"}, "junk"]
        got = ls.write(self.said, [], asker=self.ask({"cut": cut}, {"cut": cut}))
        text = heard(self.said, got["segments"])
        for bad in ("crash", "What about", "course"):
            self.assertNotIn(bad, text)

    def test_a_misheard_name_is_kept_and_respelled_but_numbers_are_not(self):
        line = spoken("I think Anthropoc is worth 35 billion today.")
        run, = ls.pick_words(line, "I think Anthropic is worth 95 billion today.")
        self.assertIn("Anthropic", [w["word"] for w in line["words"]])
        self.assertIn("35", [w["word"] for w in line["words"]])

    def test_a_line_is_never_used_twice(self):
        cut = [{"line": 3, "say": self.said[3]["text"]}] * 3
        self.assertEqual(len(ls.segments_for(cut, self.said)), 1)

    def test_asks_once_more_when_the_length_is_wrong_then_keeps_the_best(self):
        short = {"cut": [{"line": 3, "say": self.said[3]["text"]}]}
        full = {"cut": [{"line": i, "say": self.said[i]["text"]} for i in (0, 2, 3)]}
        got = ls.write(self.said, [], asker=self.ask(short, full))
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("only", self.prompts[1])
        self.assertEqual(got["engine"], "test")

    def test_without_ai_his_whole_answers_minus_the_warm_up(self):
        got = ls.write(self.said, [], asker=ls._no_ai)
        text = heard(self.said, got["segments"])
        self.assertTrue(text.startswith("I think the valuation") or text.startswith("the valuation"), text[:40])
        self.assertTrue(text.endswith("at all."))
        self.assertNotIn("What about", text)
        self.assertEqual(got["engine"], "")
        self.assertIn("full answer", got["note"])

    def test_only_long_pauses_and_ums_are_trimmed(self):
        line = spoken("we um think that this holds up well over time")
        for w in line["words"][5:]:
            w["start"], w["end"] = w["start"] + 0.7, w["end"] + 0.7
        for w in line["words"][8:]:
            w["start"], w["end"] = w["start"] + 2, w["end"] + 2
        parts = ls.without_pauses([line], [{"start": 0, "end": line["words"][-1]["end"], "role": "hook"}])
        self.assertEqual(len(parts), 3)  # at "um" and at the two-second pause, not at the short one
        self.assertEqual(heard([line], parts), "we think that this holds up well over time")
        self.assertLess(parts[2]["start"] - parts[1]["end"], 2)

    def test_nothing_to_cut_says_so(self):
        with self.assertRaisesRegex(ValueError, "barely talk"):
            ls.write(script(("I agree.", True), (self.LONG, False)), [], asker=ls._no_ai)

    def test_cuts_never_take_in_a_neighbour_word(self):
        line = spoken("one two three four five six seven eight nine ten", pace=0.2)
        for w in line["words"]:
            w["end"] = round(w["start"] + 0.2, 3)  # no gaps at all
        segs = ls.segments_for([{"line": 0, "say": "three four five six"}], [line])
        self.assertEqual(heard([line], segs), "three four five six")


class InTheApp(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", self.dir / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.dir / "clipcutter.db"))
        self.enterContext(patch.object(ls, "APP_DIR", self.dir))
        self.enterContext(patch.object(ls, "ai_in_use", return_value={"name": "", "cost": ""}))
        cc_db.init_db()
        self.video = self.dir / "ant.mp4"
        self.video.write_bytes(b"0" * 64)
        self.sql("INSERT INTO sessions (id, youtube_url, video_title) VALUES ('s1', '', 'Live')")
        for i, (note, a, b) in enumerate((("ant", 0, 300), ("ant2", 200, 500), ("cyber", 900, 1200))):
            self.sql("INSERT INTO clips (id, session_id, note, center_seconds, window_seconds, start_seconds, end_seconds, status, raw_file) VALUES (?, 's1', ?, 0, 300, ?, ?, 'exported', ?)",
                     f"c{i}", note, a, b, str(self.video))
        self.web = cc.app.test_client()
        self.said = script(("The index has to buy this on Monday and that is forced buying from everyone. " * 5, True), ("I would not chase it here.", True))
        words = [w for l in self.said for w in l["words"]]
        for name, value in (("join", lambda c, d: str(self.video)), ("transcript", lambda p, h: words), ("side", lambda p, s: "right"), ("_sound", lambda *a: None),
                            ("preview", lambda p, s, w, o: str(o))):
            self.enterContext(patch.object(ls, name, value))
        self.enterContext(patch.object(voice, "who", return_value=None))
        with sh._MINE_TASKS_LOCK:
            sh._MINE_TASKS.clear()

    def sql(self, q, *args):
        with cc_db.with_db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
        return rows

    def post(self, groups, **more):
        return self.web.post("/api/sessions/s1/live-shorts", json={"groups": groups, **more}, base_url=BASE, headers={"Origin": BASE})

    def wait(self):
        for _ in range(200):
            t = ls.running("s1")
            if t and t["status"] != "running":
                return t
            time.sleep(0.02)
        self.fail("still running")

    def test_a_draft_lands_in_his_ideas_and_making_it_again_replaces_it(self):
        self.assertEqual([g["names"] for g in self.web.get("/api/sessions/s1/live-shorts", base_url=BASE).json["groups"]], [["ant", "ant2"], ["cyber"]])
        self.assertEqual(self.post([["c0", "c1"]], use_ai=False).status_code, 200)
        self.assertEqual(self.wait()["status"], "done")
        card, = ideas.listing()
        self.assertEqual((card["title"], card["source_name"], card["preview"]), ("Ant", "ant + ant2", True))
        self.assertIn("full answer", card["draft_note"])
        spec = sh.get_short_job(card["id"])["spec"]
        self.assertEqual((spec["speaker_focus"], spec["live_clips"]), ("right", ["c0", "c1"]))
        self.assertEqual(self.web.get("/api/sessions/s1/live-shorts", base_url=BASE).json["groups"][0]["drafts"][0]["stage"], "idea")
        self.post([["c0", "c1"]], use_ai=False)
        self.wait()
        self.assertEqual([i["id"] for i in ideas.listing()], [card["id"]])

    def test_one_bad_clip_does_not_stop_the_rest(self):
        real = ls.draft
        with patch.object(ls, "draft", side_effect=lambda s, ids, *a: real(s, ids, *a) if ids == ["c2"] else (_ for _ in ()).throw(RuntimeError("no video"))):
            self.post([["c0", "c1"], ["c2"]], use_ai=False)
            t = self.wait()
        self.assertEqual((len(t["result"]["made"]), t["result"]["failed"][0]["why"]), (1, "no video"))

    def test_only_this_streams_clips(self):
        self.assertEqual(self.post([["nope"]]).status_code, 400)
        self.assertEqual(self.post("junk").status_code, 400)

    def test_drafts_look_like_the_last_short_he_finished(self):
        sh.create_short_job(source_kind="edited_short", spec={"caption_style": "gold_box", "caption_y": 1114, "layout": "presenter_cutout"})
        self.assertEqual((ls.usual_look()["caption_style"], ls.usual_look()["caption_y"]), ("gold_box", 1114))

    def test_automatic_only_when_he_turned_it_on(self):
        with patch.object(ls, "start") as go:
            ls.after_cutting("s1")
            go.assert_not_called()
            self.web.put("/api/auto-live/settings", json={"auto_draft_shorts": True}, base_url=BASE, headers={"Origin": BASE})
            ls.after_cutting("s1")
            go.assert_called_once_with("s1", [["c0", "c1"], ["c2"]])

    def test_old_joined_recordings_are_let_go_only_when_no_short_needs_them(self):
        folder = self.dir / "sessions" / "s1" / "joined"
        folder.mkdir(parents=True)
        files = {n: folder / f"joined_{n}.mp4" for n in ("waiting", "posted", "recent", "nobody")}
        old = time.time() - 9 * 86400
        for f in files.values():
            f.write_bytes(b"x")
            os.utime(f, (old, old))
        for name, stage in (("waiting", "idea"), ("posted", "posted"), ("recent", "posted")):
            j = sh.create_short_job(source_kind=ls.SOURCE_KIND, spec={"source_video": str(files[name])}, lifecycle_stage=stage)
            if name != "recent":
                self.sql("UPDATE short_jobs SET updated_at = datetime('now', '-9 days') WHERE id = ?", j["id"])
        self.assertEqual({f.name for f in ls.unused_joins(time.time() - 7 * 86400)}, {"joined_posted.mp4", "joined_nobody.mp4"})


class TheYes(unittest.TestCase):
    def test_a_yes_keeps_the_cut_he_previewed(self):
        src = (Path(__file__).resolve().parents[1] / "cc_short_ideas.py").read_text()
        self.assertIn('tighten_script=not job["spec"].get("keep_full_cut")', src)
        self.assertIn('"keep_full_cut": True', Path(ls.__file__).read_text())


if __name__ == "__main__":
    unittest.main()
