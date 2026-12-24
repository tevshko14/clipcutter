"""Shorts straight from a stream: marks -> clips -> drafts -> yes. YouTube, the voice models and the AI are always faked."""
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_autocut as ac
import cc_config
import cc_db
import cc_live_shorts as live
import cc_short_ideas as ideas
import cc_shorts as sh
import cc_show_shorts as ss
import cc_title_lab as tlab
import clipcutter as cc

BASE = "http://127.0.0.1:5557"
URL = "https://www.youtube.com/watch?v=abc12345678"
PLAN, KEY = {"name": "your Claude plan", "cost": "no extra cost"}, {"name": "your Gemini key", "cost": "usually under 10 cents each"}


class ShowShorts(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", self.dir / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.dir / "clipcutter.db"))
        cc_db.init_db()
        ac.ensure_tables()
        self.ai, self.away, self.bad, self.asked = PLAN, False, set(), []
        self.enterContext(patch.object(live, "ai_in_use", lambda: self.ai))
        self.enterContext(patch.object(live, "draft", self.draft))
        self.enterContext(patch.dict(sh._MINE_TASKS, clear=True))
        self.cut_ok = True
        self.cutter = ac.AutoCutter(lambda url: {"ready": True, "full_quality": True, "duration": 7200, "release_timestamp": None}, cc._create_auto_session,
                                    lambda c, _u: self.pull(c), self.pull, self.dir, sleep=lambda _s: None, asked=ss.wanted)
        self.cutter.free_gb = lambda: 100.0
        self.enterContext(patch.object(cc, "autocut", self.cutter))
        self.youtube = self.enterContext(patch.object(cc, "download_clip"))
        self.local = self.enterContext(patch.object(cc, "extract_clip_local", side_effect=lambda c, _f: self.pull(c)))
        self.web = cc.app.test_client()
        self.sql("INSERT OR REPLACE INTO auto_cut_since (id, since) VALUES (1, ?)", time.time() - 86400)

    def sql(self, q, *args):
        with cc_db.with_db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
        return rows

    def pull(self, clip_id):
        self.sql("UPDATE clips SET status = ?, error_text = ? WHERE id = ?", *(("exported", "") if self.cut_ok else ("error", "No sound in it")), clip_id)

    def draft(self, session_id, ids, say=lambda t: None, use_ai=True, plan_only=False):
        self.asked.append((tuple(ids), plan_only))
        names = [c["note"] for c in live._clips(session_id) if c["id"] in ids]
        if self.away:
            raise live.PlanAway("You've hit your limit")
        if self.bad & set(names):
            raise ValueError("You barely talk in this one, so there is nothing to cut.")
        return sh.create_short_job(source_kind=live.SOURCE_KIND, source_id=session_id, title=" + ".join(names), lifecycle_stage="idea", spec={"live_clips": ids})

    def show(self, sid="s1", ended_ago=3600, marks=((600, "nvda"), (900, "nvda 2"), (3000, "amd")), stamps=0, url=URL):
        at = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - ago))
        self.sql("INSERT INTO shows (id, title, youtube_url, started_at, ended_at) VALUES (?, 'Power Hour', ?, ?, ?)", sid, url, at(ended_ago + 5400), at(ended_ago))
        for n, (sec, note) in enumerate(marks):
            self.sql("INSERT INTO show_entries (id, show_id, type, note, elapsed_seconds) VALUES (?, ?, 'clip', ?, ?)", f"{sid}m{n}", sid, note, sec)
        for n in range(stamps):
            self.sql("INSERT INTO show_entries (id, show_id, type, note, elapsed_seconds) VALUES (?, ?, 'timestamp', 'x', 5)", f"{sid}t{n}", sid)

    def page(self, sid="s1"):
        return self.web.get(f"/api/shows/{sid}/shorts", base_url=BASE).get_json()

    def press(self, sid="s1", **body):
        return self.web.post(f"/api/shows/{sid}/shorts", json=body, base_url=BASE, headers={"Origin": BASE})

    def go(self, times=3, streaming=False):
        for _ in range(times):
            ss.tick(streaming)
            for t in list(sh._MINE_TASKS.values()):
                for _ in range(300):
                    if t["status"] != "running":
                        break
                    time.sleep(0.01)

    def states(self, sid="s1"):
        return [("+".join(r["names"]), r["state"]) for r in self.page(sid)["rows"]]

    def test_marks_become_drafts_without_a_click(self):
        self.show()
        page = self.page()
        self.assertEqual((page["on"], self.states()), (True, [("nvda+nvda 2", "waiting"), ("amd", "waiting")]))
        self.cutter.tick()
        self.assertEqual(self.states(), [("nvda+nvda 2", "next"), ("amd", "next")])
        self.go()
        self.assertEqual(self.states(), [("nvda+nvda 2", "draft"), ("amd", "draft")])
        self.assertEqual([p for _, p in self.asked], [True, True])  # never with a paid key
        self.assertFalse(self.page()["on"])  # finished

    def test_nothing_by_itself_when_he_switched_it_off(self):
        self.web.put("/api/auto-live/settings", json={"auto_draft_shorts": False}, base_url=BASE, headers={"Origin": BASE})
        self.show()
        self.assertFalse(self.page()["on"])
        self.cutter.tick()
        self.go()
        self.assertEqual((self.asked, self.states()), ([], [("nvda+nvda 2", "clip"), ("amd", "clip")]))
        self.press(action="make")
        self.go()
        self.assertEqual(len(self.asked), 2)

    def test_a_stream_from_weeks_ago_and_automatic_cutting_off(self):
        self.web.put("/api/auto-live/settings", json={"auto_cut": False}, base_url=BASE, headers={"Origin": BASE})
        self.show(ended_ago=20 * 86400)
        self.cutter.tick()
        self.assertEqual((self.page()["on"], self.states()[0][1]), (False, "waiting"))
        self.assertTrue(self.press(action="make").get_json()["on"])
        self.cutter.tick()
        self.go()
        self.assertEqual(self.states(), [("nvda+nvda 2", "draft"), ("amd", "draft")])

    def test_a_recording_on_this_mac_skips_youtube(self):
        film = self.dir / "stream.mp4"
        film.write_bytes(b"x")
        self.show(url="")
        self.assertEqual(self.press(action="make", local_file=str(self.dir / "gone.mp4")).status_code, 400)
        self.press(action="make", local_file=str(film))
        for _ in range(200):
            if all(s == "next" for _, s in self.states()):
                break
            time.sleep(0.01)
        self.cutter.tick()
        self.go()
        self.assertEqual(self.states(), [("nvda+nvda 2", "draft"), ("amd", "draft")])
        self.youtube.assert_not_called()

    def test_timestamps_still_come_first(self):
        self.show(stamps=2)
        self.assertIn("timestamps", self.press(action="make").get_json()["auto_cut"]["text"])
        self.cutter.tick()
        self.assertEqual(self.states()[0][1], "waiting")
        film = self.dir / "stream.mp4"
        film.write_bytes(b"x")
        self.assertEqual(self.press(action="make", local_file=str(film)).status_code, 409)

    def test_without_his_plan_it_waits_and_never_uses_a_key(self):
        self.ai = KEY
        self.show()
        self.cutter.tick()
        self.go()
        page = self.page()
        self.assertEqual((self.asked, page["hold"], page["rows"][0]["state"]), ([], ss.PLAN_AWAY, "next"))
        self.ai = PLAN
        self.go()
        self.assertEqual(self.asked, [])  # not before the wait is over
        self.sql("UPDATE show_shorts SET try_at = 1")
        self.go()
        self.assertEqual((self.page()["hold"], self.states()[1]), ("", ("amd", "draft")))

    def test_the_plan_runs_out_half_way(self):
        self.show()
        self.cutter.tick()
        self.away = True
        self.go()
        self.assertEqual((len(self.asked), self.page()["hold"]), (1, ss.PLAN_AWAY))  # the second isn't even tried
        for _ in range(ss.MOST_TRIES):
            self.sql("UPDATE show_shorts SET try_at = 1")
            self.go(1)
            self.page()
        self.assertEqual([s for _, s in self.states()], ["failed", "failed"])
        self.go()
        self.assertEqual(len(self.asked), ss.MOST_TRIES)  # and it stops asking
        self.away = False
        self.press(action="one", clips=self.page()["rows"][1]["clips"])
        self.go()
        self.assertEqual(self.states(), [("nvda+nvda 2", "failed"), ("amd", "draft")])

    def test_one_that_cannot_be_cut_does_not_stop_the_others(self):
        self.bad = {"nvda"}
        self.show()
        self.cutter.tick()
        self.go()
        rows = self.page()["rows"]
        self.assertEqual(([r["state"] for r in rows], rows[0]["text"]), (["failed", "draft"], "You barely talk in this one, so there is nothing to cut."))
        self.assertEqual(len(self.asked), 2)  # not over and over
        self.press(action="make")
        self.go()
        self.assertEqual(len(self.asked), 3)

    def test_stop_and_dont_cut(self):
        self.show()
        self.web.post("/api/shows/s1/auto-cut", json={"action": "skip"}, base_url=BASE, headers={"Origin": BASE})
        self.cutter.tick()
        self.assertEqual((self.page()["on"], self.states()[0][1]), (False, "waiting"))
        self.press(action="make")
        self.cutter.tick()
        self.press(action="stop")
        self.go()
        self.assertEqual((self.asked, self.states()[0][1]), ([], "clip"))

    def test_nothing_is_drafted_while_he_streams(self):
        self.show()
        self.cutter.tick()
        self.go(streaming=True)
        self.assertEqual(self.asked, [])

    def test_a_clip_that_failed_is_named(self):
        self.show(marks=((600, "nvda"),))
        self.press(action="make")
        self.cut_ok = False
        self.cutter.tick()
        row = self.page()["rows"][0]
        self.assertEqual((row["state"], row["text"]), ("stopped", "No sound in it"))
        self.assertEqual(self.press(action="one", clips=row["clips"]).status_code, 409)

    def test_yes_no_and_the_finished_short_on_the_same_row(self):
        self.show(marks=((600, "nvda"),))
        self.cutter.tick()
        self.go()
        row = lambda: self.page()["rows"][0]
        short = row()["draft"]["id"]
        ideas.answer(short, False, reason="boring", note="seen it")
        self.assertEqual((row()["state"], row()["draft"]["reason"], row()["draft"]["note"]), ("passed", "Not interesting enough", "seen it"))
        ideas.undo_no(short)
        ideas.answer(short, True)
        self.assertEqual(row()["state"], "making")
        sh.update_short_job(short, status="error", error_text="No AI was available")
        self.assertEqual((row()["state"], row()["text"]), ("error", "No AI was available"))
        film = self.dir / "out.mp4"
        film.write_bytes(b"x")
        sh.update_short_job(short, status="ready", output_mp4_path=str(film), render_meta={"duration_sec": 90, "held": [{"id": "a"}, {"id": "b", "empty": True}]})
        self.assertEqual((row()["state"], row()["short"]["seconds"], row()["short"]["notes"]),
                         ("ready", 90, ["1 graphic is left out until you confirm the number or quote."]))
        sh.update_short_job(short, lifecycle_stage="scheduled")
        self.assertEqual(row()["state"], "approved")

    def test_no_marks_and_unknown_shows(self):
        self.show(marks=())
        self.assertEqual((self.page()["rows"], self.press(action="make").status_code, self.press(action="dance").status_code), ([], 400, 400))
        self.assertEqual(self.web.get("/api/shows/nope/shorts", base_url=BASE).status_code, 404)

    def test_only_his_plan_is_asked(self):
        with patch.object(tlab, "_find_cli_bin", return_value="/x/claude"), patch.object(tlab, "_is_claude_cli_logged_in", return_value=True), \
                patch.object(tlab, "_call_claude_cli_json", side_effect=RuntimeError("limit reached")), self.assertRaisesRegex(live.PlanAway, "limit"):
            live.ask_plan("x")
        with patch.object(tlab, "_find_cli_bin", return_value=""), self.assertRaises(live.PlanAway):
            live.ask_plan("x")


if __name__ == "__main__":
    unittest.main()
