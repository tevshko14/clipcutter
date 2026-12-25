"""The opening of a finished video, with a made-up edit in a made-up project file."""

import datetime as dt
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cc_edit_lessons as lessons
import cc_leave as cl
import cc_numbers as nb
import cc_opening as op
import cc_review as rv
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)
FPS = 30.0
LINE = "So here is why. Without further ado, let's get into the news. Okay, let's get into the content but first, subscribe and hit the bell to follow along. Well the story is this one."


def said(text, start=0.0, each=0.5):
    return [{"start": start + i * each, "end": start + i * each + 0.4, "word": w} for i, w in enumerate(text.split())]


def clip(start, sec, src=0.0, file="9 - x.mp4", audio=True, zero=108000):
    return {"name": file, "file": file, "path": "/x/" + file, "start": zero + start * FPS, "frames": sec * FPS, "src": src * FPS, "audio": audio, "track": 0}


def edit(*extra, length=600):
    """He took 10 s off the start of the recording, and put an ad of 5 s in after the first 20 s."""
    talk = [clip(0, 20, 10), clip(25, length - 25, 30)]
    return {"name": "t", "created": 1, "talk": talk, "clips": sorted([*talk, *extra], key=lambda c: c["start"])}


def words(text, start=0.0, each=0.5):
    return [[w["start"], w["word"]] for w in said(text, start, each)]


class Moments(unittest.TestCase):
    def test_words_and_graphics_are_placed_where_the_finished_video_has_them(self):
        units = [{"words": said("cut away", 2)}, {"words": said("first", 12)}, {"words": said("later", 31)}]
        found = op.place(units, FPS, edit(clip(3, 4, file="a.png", audio=False), clip(3.2, 4, file="back.png", audio=False), clip(9, 2, file="Tevis_Custom_TitleCard_Animated.mp4", audio=False), clip(12, 2, file="b.mov", audio=False)), "9 - x")
        self.assertEqual(found["words"], [[2.0, "first"], [26.0, "later"]])
        self.assertEqual(found["on"], [3.0, 12.0])
        self.assertEqual(found["sec"], 600)

    def test_the_four_moments(self):
        found = {"words": words(LINE), "on": [2.5, 9]}
        got = {m["key"]: m["sec"] for m in op.moments(found)}
        by = lambda w: next(at for at, x in found["words"] if x.startswith(w))
        self.assertEqual(got, {"graphic": 2.5, "over": by("Without"), "ask": by("subscribe"), "story": by("Well")})

    def test_without_a_subscribe_line_the_story_starts_after_the_hand_over(self):
        found = {"words": words("Without further ado. Let's get right into the news. Okay, let's get into the content. They reported 63 billion."), "on": [0.2]}
        self.assertEqual([m["key"] for m in op.moments(found)], ["over", "story"])
        self.assertEqual(next(m["sec"] for m in op.moments(found) if m["key"] == "story"), next(at for at, w in found["words"] if w == "They"))

    def test_an_opening_without_that_line_says_nothing_about_it(self):
        self.assertEqual(op.moments({"words": words("I bought more. Subscribe to my channel."), "on": []}), [])
        self.assertEqual(op.moments({"words": [], "on": [4]}), [{"key": "graphic", "sec": 4}])

    def test_a_subscribe_much_later_is_not_the_one(self):
        found = {"words": words("Without further ado, let's get into the news. They reported it.") + words("Subscribe now. Bye.", 80), "on": []}
        self.assertEqual([m["key"] for m in op.moments(found)], ["over", "story"])

    def test_cost_is_next_to_the_same_time_around_it(self):
        even = [0.99 ** i for i in range(100)]
        lost, normal = op.cost(even, 600, 60, 90)
        self.assertAlmostEqual(lost, normal, 2)
        steep = [n * (0.8 if i >= 12 else 1) for i, n in enumerate(even)]
        lost, normal = op.cost(steep, 600, 60, 90)
        self.assertGreater(lost, normal + 0.15)
        self.assertIsNone(op.cost(even, 600, 60, 63))    # half a step of YouTube's
        self.assertIsNone(op.cost(even, 600, 20, 60))    # nothing before it to hold it next to

    def test_level_reads_between_two_steps(self):
        self.assertAlmostEqual(op.level([1, 0.5], 50, 100), 0.75)
        self.assertEqual((op.level([1, 0.5], 0, 100), op.level([1, 0.5], 100, 100)), (1, 0.5))


class Page(unittest.TestCase):
    """Seven videos cut here, each with a finished edit in a real, tiny project file."""

    def setUp(self):
        cc.app.config["TESTING"] = True
        lessons.ensure_tables()
        cl._tables()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "Project.db"
        self.project(600)
        self.vs = [{"id": f"op{i}", "title": f"op{i}", "type": "Video", "ticker": "SOFI", "date": (TODAY - dt.timedelta(days=9 + i)).isoformat(), "sec": 600, "views": 1000} for i in range(7)]
        curve = [round(1 - i * 0.006, 4) for i in range(100)]
        with cl.with_db() as c:
            c.execute("DELETE FROM channel_curves")
            if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'finished_openings'").fetchone():
                c.execute("DELETE FROM finished_openings")
            for v in self.vs:
                units = [{"uid": 1, "keep": True, "words": said(LINE, 40)}]
                c.execute("INSERT OR REPLACE INTO roughcut_jobs (id, video_path, video_filename, status, stage, timeline_json, analysis_json) VALUES (?,?,?,?,?,?,?)", (v["id"], "x", "9 - x.mp4", "ready", "published", json.dumps({"fps": FPS, "clips": [{"src_start": 0, "src_end": 90, "tl_start": 0, "tl_end": 90, "unit_ids": [1]}]}), json.dumps({"units": units})))
                c.execute("INSERT OR REPLACE INTO edit_lessons VALUES (?,?,?,?,?,?,?,?)", (v["id"], "p", str(self.db), 5.0, "9 - x.mp4", "", time.time(), "{}"))
                c.execute("INSERT OR REPLACE INTO channel_curves VALUES (?,?,?,?,?)", (v["id"], 1.0, "2026-12-24", json.dumps(curve), json.dumps([.5] * 100)))
            c.commit()
        links = mock.patch.object(op, "linked", lambda vs: [(v, {"job": v["id"], "at": "1"}) for v in vs if v["id"].startswith("op")])
        links.start()
        self.addCleanup(links.stop)
        self.addCleanup(self.clean)
        rv._READ.clear()

    def clean(self):
        with cl.with_db() as c:
            for t, k in (("roughcut_jobs", "id"), ("edit_lessons", "job_id"), ("channel_curves", "video"), ("finished_openings", "job")):
                if c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (t,)).fetchone():
                    c.execute(f"DELETE FROM {t} WHERE {k} LIKE 'op%'")
            c.commit()

    def project(self, length):
        self.db.unlink(missing_ok=True)
        c = sqlite3.connect(self.db)
        c.executescript('''CREATE TABLE Sm2TiItem (Name, Start, Duration, "In", MediaFilePath, Sm2TiTrack_id); CREATE TABLE Sm2TiTrack (Sm2TiTrack_id, Type);
            CREATE TABLE Sm2SequenceContainer_Sm2TiTrack (DbOwner, DbAssociate, DbIndex); CREATE TABLE Sm2SequenceContainer (Sm2SequenceContainer_id, Sm2Sequence_id);
            CREATE TABLE Sm2Sequence (Sm2Sequence_id, Sm2Timeline_id); CREATE TABLE Sm2Timeline (Sm2Timeline_id, Name, CreateTimeInSecs, Sequence);
            INSERT INTO Sm2TiTrack VALUES ('v',0),('a',1); INSERT INTO Sm2SequenceContainer_Sm2TiTrack VALUES ('o','v',1),('o','a',0);
            INSERT INTO Sm2SequenceContainer VALUES ('o','s'); INSERT INTO Sm2Sequence VALUES ('s','t'); INSERT INTO Sm2Timeline VALUES ('t','T',1,'s');''')
        step = length / 5
        for i in range(5):
            c.execute("INSERT INTO Sm2TiItem VALUES (?,?,?,?,?,?)", ("9 - x", 108000 + i * step * FPS, step * FPS, i * step * FPS, "/x/9 - x.mp4", "a"))
        for at in (4, 12):
            c.execute("INSERT INTO Sm2TiItem VALUES (?,?,?,?,?,?)", ("card", 108000 + at * FPS, 90, 0, f"/x/card{at}.png", "v"))
        c.commit()
        c.close()

    def test_marks_are_added_and_everything_else_stays_the_same(self):
        got = cl.page(self.vs, TODAY, "Video")
        with mock.patch.object(op, "add", return_value=None):
            before = cl.page(self.vs, TODAY, "Video")
        self.assertTrue(all("opening" in u for u in got["uploads"]))
        self.assertEqual([m["key"] for m in got["uploads"][0]["opening"]["marks"]], ["graphic", "over", "ask", "story"])
        self.assertEqual((got["over"]["n"], before["over"]), (7, None))
        for u in got["uploads"]:
            u.pop("opening")
        self.assertEqual({**got, "over": None}, before)

    def test_the_project_file_is_never_changed(self):
        before, when = self.db.read_bytes(), self.db.stat().st_mtime_ns
        cl.page(self.vs, TODAY, "Video")
        self.assertEqual((self.db.read_bytes(), self.db.stat().st_mtime_ns, [p.name for p in self.db.parent.iterdir()]), (before, when, ["Project.db"]))

    def test_an_edit_of_another_length_is_not_used(self):
        self.project(640)
        got = cl.page(self.vs, TODAY, "Video")
        self.assertFalse(any("opening" in u for u in got["uploads"]))
        self.assertIsNone(got["over"])

    def test_it_is_read_once_and_stays_when_the_project_is_gone(self):
        with mock.patch.object(op.rr, "timelines", side_effect=op.rr.timelines) as look:
            op.finished("op0"), op.finished("op0")
        self.assertEqual(look.call_count, 1)
        self.db.unlink()
        self.assertEqual(op.finished("op0")["on"], [4, 12])
        with cl.with_db() as c:
            c.execute("UPDATE edit_lessons SET mtime = 6 WHERE job_id = 'op0'")
            c.commit()
        self.assertEqual(op.finished("op0")["on"], [4, 12])
        self.assertIsNone(op.finished("op1"))

    def test_a_fault_leaves_the_curves_alone(self):
        with mock.patch.object(op, "add", side_effect=ValueError("x")):
            got = cl.page(self.vs, TODAY, "Video")
        self.assertEqual((len(got["uploads"]), got["over"]), (7, None))

    def test_only_videos_have_an_opening(self):
        with mock.patch.object(op, "add") as add:
            cl.page(self.vs, TODAY, "Livestream")
        add.assert_not_called()

    def test_insights_counts_the_graphics_he_really_used(self):
        self.assertEqual((rv.made(self.vs)["op0"]["first"], rv.made(self.vs)["op0"]["early"]), (4.0, 2))
        self.project(640)
        with cl.with_db() as c:
            c.execute("DELETE FROM finished_openings")
            c.commit()
        self.assertEqual(rv.made(self.vs)["op0"]["early"], 0)  # back to the rough cut, which has none


if __name__ == "__main__":
    unittest.main()
