"""Learning from his finished Resolve edits, and the ad in the timeline. Resolve projects here are made up in a temp folder."""
import json
import re
import sqlite3
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_config
import cc_db
import cc_director_v2 as v2
import cc_edit_lessons as el
import cc_motion as mot
import cc_motion_registry as reg
import cc_resolve_read as rr
import cc_roughcut as rc
import clipcutter as cc

BASE = "http://127.0.0.1:5557"
HERE = {"Origin": BASE}


def line(uid, start, text, keep=True, cat="", secs=2.0, **more):
    return {"uid": uid, "start": float(start), "end": float(start) + secs, "text": text, "words": [], "sid": None, "para_idx": None,
            "keep": keep, "auto_keep": keep, "cut_category": cat, "cut_reason": "cut" if cat else "", "review_note": "", **more}


def spoken(uid, start, text):
    return line(uid, start, text, secs=3.0, words=[{"word": w, "start": start + k, "end": start + k + .9, "prob": 1} for k, w in enumerate(text.split())])


def clip(src, frames, start=0, file="900 - test_synced+300ms_look2_ab.mp4", audio=True, name="", path=""):
    return {"name": name, "file": file, "path": path, "start": start, "frames": frames, "src": src, "audio": audio, "track": 0}


def secs(v):
    return float(Fraction(v.rstrip("s")))


def write_project(folder: Path, clips, name="Timeline 1"):
    """A Resolve project file with only the parts the reader uses."""
    folder.mkdir(parents=True)
    c = sqlite3.connect(folder / "Project.db")
    c.executescript("""
        CREATE TABLE Sm2TiItem (Name, Start, Duration, "In", MediaFilePath, Sm2TiTrack_id);
        CREATE TABLE Sm2TiTrack (Sm2TiTrack_id, Type);
        CREATE TABLE Sm2SequenceContainer_Sm2TiTrack (DbOwner, DbAssociate, DbIndex);
        CREATE TABLE Sm2SequenceContainer (Sm2SequenceContainer_id, Sm2Sequence_id);
        CREATE TABLE Sm2Sequence (Sm2Sequence_id, Sm2Timeline_id);
        CREATE TABLE Sm2Timeline (Sm2Timeline_id, Name, CreateTimeInSecs, Sequence);
        INSERT INTO Sm2TiTrack VALUES ('v', 0), ('a', 1);
        INSERT INTO Sm2SequenceContainer_Sm2TiTrack VALUES ('box', 'v', 0), ('box', 'a', 0);
        INSERT INTO Sm2SequenceContainer VALUES ('box', 'seq'); INSERT INTO Sm2Sequence VALUES ('seq', 'tl');""")
    c.execute("INSERT INTO Sm2Timeline VALUES ('tl', ?, 100, 'seq')", (name,))
    for k in clips:
        c.execute("INSERT INTO Sm2TiItem VALUES (?,?,?,?,?,?)", (k["name"], str(k["start"]), f"{k['frames']}|00ff", str(k["src"]), k["path"] or f"/x/{k['file']}", "a" if k["audio"] else "v"))
    c.commit()
    c.close()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", self.root / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.root / "clipcutter.db"))
        self.lib = self.root / "lib"
        (self.root / "dblist.conf").write_text(f"Local:{self.lib}:DISK\n")
        self.enterContext(patch.object(rr, "DB_LIST", self.root / "dblist.conf"))
        self.projects = self.lib / "Resolve Projects/Users/guest/Projects"
        self.projects.mkdir(parents=True)
        cc_db.init_db()
        self.web = cc.app.test_client()


class SentenceStarts(Base):
    def cut(self, *lines):
        units = list(lines)
        n = el.keep_sentence_starts(units)
        return n, [u["keep"] for u in units]

    def test_first_words_of_a_sentence_come_back(self):
        n, keep = self.cut(line(1, 0, "Crypto volumes", False, "sliver", 1.0), line(2, 1.1, "fell 48% year over year."))
        self.assertEqual((n, keep), (1, [True, True]))

    def test_a_restored_line_leaves_no_marker_behind(self):
        units = [line(1, 0, "Crypto volumes", False, "sliver", 1.0), line(2, 1.1, "fell 48% year over year.")]
        el.keep_sentence_starts(units)
        self.assertEqual((units[0]["review_note"], units[0]["cut_category"], units[0]["cut_reason"], units[0]["auto_keep"]), ("", "", "", True))

    def test_real_stumbles_stay_cut(self):
        nxt = line(2, 1.1, "The company is growing fast.")
        for bad in (line(1, 0, "The company is", False, "stumble", 1.0),         # said again right after
                    line(1, 0, "Crypto volumes and-", False, "stumble", 1.0),    # breaks off
                    line(1, 0, "Crypto", False, "sliver", 1.0),                  # one word
                    line(1, -1, "Crypto volumes", False, "sliver", 1.0),         # he stopped first
                    line(1, 0, "Crypto volumes", False, "multi_take", 1.0)):     # a whole other take
            self.assertEqual(self.cut(bad, dict(nxt))[1], [False, True], bad)
        self.assertEqual(self.cut(line(1, 0, "Crypto volumes", False, "sliver", 1.0), line(2, 1.1, "fell 48%.", False, "retake"))[0], 0)

    def test_said_again_a_few_lines_later_is_a_retake(self):
        self.assertEqual(self.cut(line(1, 0, "Crypto volumes really", False, "retake", 1.0), line(2, 1.1, "sorry."),
                                  line(3, 4, "Crypto volumes really fell."))[0], 0)

    def test_more_first_words_he_puts_back(self):
        before = line(0, -2.4, "That is the deal.")
        for start, pause, nxt in (("Nebius", .36, "is supposed to provide 12 billion of capacity."), ("In Missouri,", .46, "Octus reported in December that a judge ruled."),
                                  ("But what I do like here is", .06, "I do like the repeat business."), ("If Ethereum", .42, "can stay above the level and hold it,"),
                                  ("Secondly...", .48, "As prediction markets become larger, revenue grows.")):
            got = self.cut(dict(before), line(1, 0, start, False, "sliver", 1.0), line(2, 1 + pause, nxt), line(3, 6, "Now something in the other direction."))
            self.assertEqual(got[1], [True] * 4, start)

    def test_loose_words_still_go(self):
        before = line(0, -2.4, "That is the deal.")
        for start, pause, nxt in (("So", .1, "my exposure is a lot right now."), ("Index,", .58, "27 billion."), ("The development", .3, "the development is big."),
                                  ("Much more.", .45, "The stock would fall harder."), ("And for", .8, "everyone at home this matters.")):
            got = self.cut(dict(before), line(1, 0, start, False, "sliver", 1.0), line(2, 1 + pause, nxt))
            self.assertEqual(got[1], [True, False, True], start)
        # Nothing in the video leads into it: it belongs to a take that is cut too.
        got = self.cut(line(0, -2.4, "That is the", False, "retake"), line(1, 0, "If Ethereum", False, "sliver", 1.0), line(2, 1.42, "can stay above it,"))
        self.assertEqual(got[1], [False, False, True])

    def test_switch(self):
        self.web.post("/api/lessons", json={"keep_sentence_starts": False}, base_url=BASE, headers=HERE)
        self.assertEqual(self.cut(line(1, 0, "Crypto volumes", False, "sliver", 1.0), line(2, 1.1, "fell 48%."))[0], 0)


class Comparing(Base):
    def result(self, units, his, cues=(), extra=()):
        talk = [clip(a * 30, (b - a) * 30) for a, b in his]
        return el.compare(units, 30.0, cues, {"talk": talk, "clips": talk + list(extra)})

    def test_kinds(self):
        units = [line(1, 0, "Crypto volumes", False, "sliver"), line(2, 2, "fell 48% year over year."),
                 line(3, 10, "I think the stock is worth forty dollars today"), line(4, 20, "I think the stock is really worth forty dollars", False, "multi_take"),
                 line(5, 30, "Revenue grew ten percent this quarter"), line(6, 33, "Revenue grew ten percent this quarter again"),
                 line(7, 60, "Remember to subscribe to the channel"), line(8, 80, "Goodbye everyone and thanks", False, "retake")]
        r = self.result(units, [(0, 4), (20, 22), (33, 35), (80, 82)])
        self.assertEqual([(i["kind"], i["id"]) for i in r["items"]], [("start", "1"), ("take", "4"), ("repeat", "5"), ("cut", "7"), ("back", "8")])
        self.assertTrue(r["items"][1]["later"])
        self.assertEqual(r["lines"], {"kept": 5, "cut": 3, "back": 3, "gone": 3})
        self.assertEqual(r["starts"], {"right": 1, "all": 1})

    def test_untouched_edit_teaches_nothing(self):
        r = self.result([line(1, 0, "One full sentence here."), line(2, 5, "Not this one", False, "retake")], [(0, 2)])
        self.assertEqual((r["items"], r["lines"]["back"], r["lines"]["gone"]), ([], 0, 0))

    def test_graphics(self):
        cues = [{"id": "m_0000000a", "template": "stat_hero", "status": "rendered", "label": "A"}, {"id": "m_0000000b", "template": "stat_hero", "status": "rendered", "label": "B"},
                {"id": "m_0000000c", "template": "stat_hero", "status": "pending"}, {"id": "m_0000000d", "template": "stat_hero", "status": "rendered", "enabled": False}]
        left = clip(0, 90, file="m_0000000a_stat_hero_0123456789ab.mp4", audio=False)
        r = self.result([line(1, 0, "Hi there.")], [(0, 2)], cues, [left])
        self.assertEqual([(g["label"], g["kept"]) for g in r["graphics"]], [("A", True), ("B", False)])

    def test_graphics_are_known_by_the_names_they_are_saved_under(self):
        for look in (None, "clean"):
            for t in ("stat_hero", "pip_stat_frame"):
                cue = {"id": "m_0000000a", "template": t, "status": "rendered", "label": "A", **({"look": look} if look else {})}
                name = mot.expected_cue_output_path(cue, Path("/x"))[0].name
                r = self.result([line(1, 0, "Hi there.")], [(0, 2)], [cue], [clip(0, 90, file=name, audio=False)])
                self.assertTrue(r["graphics"][0]["kept"], name)


class Scanning(Base):
    def job(self, jid="j1", stem="900 - test", stage="published", units=None, cues=()):
        units = units or [line(i, i * 3, f"Sentence number {i} about the business.", i != 3, "" if i != 3 else "retake") for i in range(8)]
        with cc_db.with_db() as c:
            c.execute("INSERT INTO roughcut_jobs (id, video_path, video_filename, status, stage, analysis_json, timeline_json, motion_json) VALUES (?,?,?,?,?,?,?,?)",
                      (jid, f"/x/{stem}.mp4", f"{stem}.mp4", "ready", stage, json.dumps({"units": units, "cut_engine": "gemini"}), json.dumps({"fps": 30.0}), json.dumps({"cues": list(cues)})))
            c.commit()

    def edit(self, folder="901 - test", keep=range(8), stem="900 - test", extra=()):
        at, clips = 0, []
        for i in keep:
            clips.append(clip(i * 90, 60, at, f"{stem}_synced+300ms_look2_ab.mp4"))
            at += 60
        write_project(self.projects / folder, clips + list(extra))

    def test_only_published_and_only_once(self):
        self.job(stage="packaging")
        self.edit()
        self.assertEqual(el.scan(), 0)
        with cc_db.with_db() as c:
            c.execute("UPDATE roughcut_jobs SET stage = 'published'")
            c.commit()
        self.assertEqual((el.scan(), el.scan()), (1, 0))
        v = el.report()["videos"][0]
        self.assertEqual((v["project"], v["lines"]["back"], v["lines"]["gone"]), ("901 - test", 1, 0))

    def test_a_comparison_from_before_a_correction_is_made_again(self):
        self.job()
        self.edit()
        self.assertEqual(el.scan(), 1)
        with cc_db.with_db() as c:
            old = json.loads(c.execute("SELECT result_json FROM edit_lessons").fetchone()[0])
            self.assertEqual(old.pop("as"), el.COMPARED_AS)
            c.execute("UPDATE edit_lessons SET result_json = ?", (json.dumps({**old, "lines": {"kept": 999}}),))
            c.commit()
        self.assertEqual((el.scan(), el.scan()), (1, 0))
        with cc_db.with_db() as c:
            self.assertNotEqual(json.loads(c.execute("SELECT result_json FROM edit_lessons").fetchone()[0])["lines"]["kept"], 999)

    def test_resolve_files_are_not_touched(self):
        self.job()
        self.edit()
        f = self.projects / "901 - test/Project.db"
        before = (f.read_bytes(), f.stat().st_mtime_ns)
        el.scan()
        self.assertEqual((f.read_bytes(), f.stat().st_mtime_ns), before)
        self.assertEqual([p.name for p in f.parent.iterdir()], ["Project.db"])

    def test_broken_project_is_skipped(self):
        self.job()
        (self.projects / "bad").mkdir()
        (self.projects / "bad/Project.db").write_bytes(b"not a database, whatever it says")
        self.edit()
        self.assertEqual(el.scan(), 1)

    def test_screen_with_nothing_and_without_resolve(self):
        r = self.web.get("/api/lessons", base_url=BASE).get_json()
        self.assertEqual((r["ok"], r["videos"], r["designs"], r["ai_on"], r["on"]), (True, [], [], False, True))
        (self.root / "dblist.conf").unlink()
        self.assertFalse(self.web.post("/api/lessons", json={"look": True}, base_url=BASE, headers=HERE).get_json()["found"])

    def test_deleted_designs_are_asked_for_less(self):
        for n in range(4):
            cues = [{"id": f"m_00000{n}{k}a", "template": "portfolio_allocation", "status": "rendered", "label": "P"} for k in range(10, 12)]
            self.job(f"j{n}", f"90{n} - test", cues=cues)
            self.edit(f"91{n}", stem=f"90{n} - test")
        self.assertEqual(el.scan(), 4)
        rules = el.graphics_rules({})
        self.assertEqual(rules, {"portfolio_allocation": {"max_per_video": 1, "often_deleted": True}})
        self.assertIn(el.DELETED_NOTE, reg.build_prompt_template_catalog(rules))
        self.assertEqual(reg.build_prompt_template_catalog(rules).count(el.DELETED_NOTE), 1)
        self.assertNotIn(el.DELETED_NOTE, reg.build_prompt_template_catalog({}))
        own = {"portfolio_allocation": {"enabled": True, "max_per_video": 3}}  # he set this himself
        self.assertEqual(el.graphics_rules(own), own)
        self.web.post("/api/lessons", json={"item": "design:portfolio_allocation", "off": True}, base_url=BASE, headers=HERE)
        self.assertEqual(el.graphics_rules({}), {})
        self.web.post("/api/lessons", json={"item": "design:portfolio_allocation", "off": False}, base_url=BASE, headers=HERE)
        self.assertTrue(el.graphics_rules({}))
        self.web.post("/api/lessons", json={"learn_from_edits": False}, base_url=BASE, headers=HERE)
        self.assertEqual(el.graphics_rules({}), {})

    def test_newer_planner_is_told_too(self):
        tl = v2.Timeline([line(1, 0, "Hello there everyone.")])
        ask = lambda avoid: v2.design_prompt([], tl, "", "", [], {"portfolio_allocation", "stat_hero"}, avoid=avoid)
        self.assertEqual((ask({"portfolio_allocation"}).count(el.DELETED_NOTE), ask(()).count(el.DELETED_NOTE)), (1, 0))

    def test_examples_stay_off_until_switched_on(self):
        self.job()
        self.edit()
        el.scan()
        self.assertEqual(el.examples(), "")
        text = el.examples(force=True)
        self.assertIn("Sentence number 3", text)
        self.assertEqual(el.examples(force=True, skip_jobs=["j1"]), "")
        item = el.report()["videos"][0]["items"][0]["id"]
        el.set_off(item, True)
        self.assertEqual(el.examples(force=True), "")

    def test_ads_come_from_a_folder_he_reuses(self):
        folder = self.root / "Ads"
        folder.mkdir()
        ads = {n: folder / f"{n}.mp4" for n in ("one", "two", "gone")}
        ads["one"].touch(), ads["two"].touch()
        other = self.root / "clip.mp4"
        other.touch()
        put = lambda p, frames=1344: clip(0, frames, 480, p.name, False, path=str(p))
        for n, extra in enumerate(([put(ads["one"])], [put(ads["one"]), put(other)], [put(ads["one"])], [put(ads["two"], 1050), put(ads["gone"])])):
            self.job(f"j{n}", f"90{n} - test")
            self.edit(f"91{n}", stem=f"90{n} - test", extra=extra)
        el.scan()
        self.assertEqual({(a["name"], a["seconds"]) for a in el.ads()}, {("one", 44.8), ("two", 35.0)})


class AdInTimeline(Base):
    UNITS = [spoken(1, 0, "First thing."), spoken(2, 3.0, "Second thing."), spoken(3, 10, "Third thing.")]
    INFO = {"width": 1920, "height": 1080, "fps": 30.0, "fps_num": 30, "fps_den": 1, "duration": 60.0, "has_audio": True, "audio_rate": 48000, "audio_channels": 2}
    TL = {"fps": 30.0, "fps_num": 30, "fps_den": 1, "clip_count": 2, "total_frames": 285, "kept_duration": 9.5, "raw_duration": 60.0, "cut_pct": 84, "markers": [{"clip_index": 0, "offset_frames": 0, "label": "M", "note": "", "tl_time": 0}], "clips": [
        {"index": 0, "start_frame": 0, "end_frame": 186, "duration_frames": 186, "src_start": 0.0, "src_end": 6.2, "tl_start": 0.0, "tl_end": 6.2, "tl_offset_frames": 0, "unit_ids": [1, 2]},
        {"index": 1, "start_frame": 297, "end_frame": 396, "duration_frames": 99, "src_start": 9.9, "src_end": 13.2, "tl_start": 6.2, "tl_end": 9.5, "tl_offset_frames": 186, "unit_ids": [3]}]}

    def spine(self, after, visuals=()):
        src, out = self.root / "v.mp4", self.root / "o.fcpxml"
        src.write_bytes(b"0")
        ad = after and {"path": "/Ads & more/Ad 1.mp4", "seconds": 40.0, "src_seconds": 0.0, "after_sec": after}
        rc.export_fcpxml(str(src), self.INFO, self.TL, str(out), mode="prevet_multitrack", units=self.UNITS, visuals=list(visuals), prevet_data={}, ad=ad)
        root = ET.parse(out).getroot()
        return root, [(e.get("ref"), secs(e.get("offset")), secs(e.get("duration"))) for e in root.find(".//spine")]

    def test_splits_when_he_talks_on(self):
        root, spine = self.spine(3.0)
        self.assertEqual(spine, [("r2", 0, 3.0), ("r_ad", 3.0, 40.0), ("r2", 43.0, 3.2), ("r2", 46.2, 3.3)])
        self.assertEqual(root.find(".//asset[@id='r_ad']/media-rep").get("src"), "file:///Ads%20%26%20more/Ad%201.mp4")
        self.assertEqual(len(root.findall(".//spine//marker[@value='M']")), 1)
        self.assertEqual(secs(root.find(".//sequence").get("duration")), 49.5)

    def test_no_sliver_between_clips(self):
        self.assertEqual(self.spine(6.05)[1], [("r2", 0, 6.2), ("r_ad", 6.2, 40.0), ("r2", 46.2, 3.3)])

    def test_no_ad_changes_nothing(self):
        self.assertEqual(self.spine(None)[1], [("r2", 0, 6.2), ("r2", 6.2, 3.3)])

    def test_a_graphic_never_runs_over_the_ad(self):
        g = self.root / "g.mp4"
        g.write_bytes(b"0" * 512)
        vis = {"id": "m1", "kind": "motion_graphic", "media_type": "video", "file_path": str(g), "filename": "g.mp4", "width": 1920, "height": 1080, "enabled": True,
               "start_sec": 1.0, "end_sec": 5.0, "duration_sec": 4.0, "native_duration_sec": 4.0, "fps_num": 30, "fps_den": 1, "has_audio": True}
        root, _ = self.spine(3.0, [vis])
        el_ = next(e for e in root.iter("asset-clip") if e.get("lane") == "1")
        self.assertLessEqual(secs(el_.get("offset")) + secs(el_.get("duration")), 3.0 + 1e-6)

    def spoken_at(self, placed, clean=False):
        """Where each caption starts, by its first word."""
        text = Path(rc.export_srt(self.UNITS, self.TL, str(self.root / "o.srt"), placed=placed, clean=clean)).read_text()
        out = {}
        for h, m, s, words in re.findall(r"(\d\d):(\d\d):(\d\d,\d+) --> .*\n(.*)", text):
            out[words.split()[0]] = round(int(h) * 3600 + int(m) * 60 + float(s.replace(",", ".")), 2)
        return out

    def export(self, ad=None, prevet=None, mode="prevet_multitrack"):
        placed = []
        (self.root / "v.mp4").write_bytes(b"0")
        rc.export_fcpxml(str(self.root / "v.mp4"), self.INFO, self.TL, str(self.root / "o.fcpxml"), mode=mode, units=self.UNITS, visuals=[], prevet_data=prevet or {}, ad=ad, placed=placed)
        return placed

    def test_captions_and_markers_follow_the_ad(self):
        ad = {"path": "/a.mp4", "seconds": 40.0, "src_seconds": 0, "after_sec": 3.0}
        self.assertEqual(self.spoken_at(self.export())["Third"], 6.3)
        got = self.spoken_at(self.export(ad))
        self.assertEqual((got["First"], got["Second"], got["Third"]), (0.0, 43.0, 46.3))
        units = [dict(u, review_note="look" if u["uid"] == 3 else "") for u in self.UNITS]
        edl = lambda placed: Path(rc.export_markers_edl(units, self.TL, str(self.root / "o.edl"), mode="rippled", placed=placed)).read_text()
        self.assertIn("00:00:06:", edl(None))
        self.assertIn("00:00:46:", edl(self.export(ad)))

    def test_captions_match_with_and_without_the_spare_clips(self):
        units = [*self.UNITS[:2], line(9, 6.5, "A cut line", False, "retake", 3.0), self.UNITS[2]]
        with patch.object(AdInTimeline, "UNITS", units):
            placed = self.export(prevet={"take_clusters": []})
            spine = [(e.get("ref"), secs(e.get("offset")), secs(e.get("duration"))) for e in ET.parse(self.root / "o.fcpxml").getroot().find(".//spine")]
            third = next(at for ref, at, _ in reversed(spine) if ref == "r2")
            self.assertGreater(third, 8)  # the spare clip sits before it
            self.assertAlmostEqual(self.spoken_at(placed)["Third"], third + 0.1, places=2)
            self.assertAlmostEqual(self.spoken_at(placed, clean=True)["Third"], 6.3, places=2)


class AdChoice(Base):
    AD = {"path": "/Ads/one.mp4", "name": "one", "seconds": 44.8, "frames": 1344.0, "src_frames": 0.0, "uses": 3, "spots": [0.6, 0.64], "last": 1}

    def setUp(self):
        super().setUp()
        self.units = [line(i, i * 5, f"This is sentence number {i} today." if i % 2 else f"Sentence {i} goes on and", secs=4.8) for i in range(60)]
        self.enterContext(patch.object(el, "ads", lambda: [self.AD]))

    def test_spots_are_between_full_sentences_near_the_usual_place(self):
        d = el.ad_choices(self.units)
        self.assertEqual(d["usual"], 0.62)
        self.assertEqual(len(d["spots"]), 5)
        self.assertTrue(all(s["uid"] % 2 for s in d["spots"]))
        self.assertLess(abs(d["spots"][0]["at"] - 0.62), 0.05)
        self.assertEqual(el.ad_spots(self.units[:5], 0.6), [])

    def test_the_choice_is_checked(self):
        ok = el.ad_for_export(self.units, {"path": "/Ads/one.mp4", "uid": "7"})
        self.assertEqual((ok["seconds"], round(ok["after_sec"], 2)), (44.8, 39.89))
        self.assertIsNone(el.ad_for_export(self.units, None))
        self.assertIsNone(el.ad_for_export(self.units, {"path": "", "uid": 7}))
        for bad in ({"path": "/etc/passwd", "uid": 7}, {"path": "/Ads/one.mp4", "uid": 999}):
            with self.assertRaises(ValueError):
                el.ad_for_export(self.units, bad)

    def test_page(self):
        with cc_db.with_db() as c:
            c.execute("INSERT INTO roughcut_jobs (id, video_path, video_filename, status, analysis_json) VALUES ('j', '/x/a.mp4', 'a.mp4', 'ready', ?)", (json.dumps({"units": self.units}),))
            c.commit()
        r = self.web.get("/api/roughcut/jobs/j/ad", base_url=BASE).get_json()
        self.assertEqual((r["planned"], r["ads"][0]["name"], len(r["spots"])), (False, "one", 5))
        self.assertEqual(self.web.get("/api/roughcut/jobs/nope/ad", base_url=BASE).status_code, 404)
        bad = self.web.post("/api/roughcut/jobs/j/export", json={"ad": {"path": "/etc/passwd", "uid": 7}, "auto_open_resolve": False}, base_url=BASE, headers=HERE)
        self.assertEqual(bad.status_code, 400)
        self.assertIn("Pick another", bad.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
