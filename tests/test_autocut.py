"""Automatic cutting of the moments he marked. YouTube is always faked here."""
import datetime as dt
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cc_autocut as ac
import cc_autolive as al
import cc_config
import cc_db
import clipcutter as cc

BASE = "http://127.0.0.1:5557"
URL = "https://www.youtube.com/watch?v=abc12345678"
NOW = 1_797_900_000.0
READY = {"ready": True, "full_quality": True, "duration": 7200, "release_timestamp": NOW - 7200}
EARLY = "YouTube VOD not ready yet (no audio stream) — wait a few minutes and click Retry."
BLOCKED = cc._classify_download_error("ERROR: HTTP Error 403: Forbidden")


def iso(ts):
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat()


class AutoCut(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", Path(tmp.name) / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", Path(tmp.name) / "clipcutter.db"))
        cc_db.init_db()
        ac.ensure_tables()
        self.clock, self.free, self.answers, self.cut, self.probes = NOW, 100.0, {}, [], []
        self.details = dict(READY)
        self.cutter = ac.AutoCutter(self.probe, cc._create_auto_session, lambda c, _u: self.pull(c), self.pull, Path(tmp.name),
                                    sleep=lambda _s: None, now=lambda: self.clock)
        self.cutter.free_gb = lambda: self.free
        self.enterContext(patch.object(cc, "autocut", self.cutter))
        self.real_downloads = self.enterContext(patch.object(cc, "download_clip"))  # nothing here may reach YouTube
        self.sql("INSERT OR REPLACE INTO auto_cut_since (id, since) VALUES (1, ?)", NOW - 86400)
        self.web = cc.app.test_client()

    def sql(self, q, *args):
        with cc_db.with_db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
        return rows

    def probe(self, url):
        self.probes.append(url)
        return dict(self.details)

    def pull(self, clip_id):
        note = self.sql("SELECT note FROM clips WHERE id = ?", clip_id)[0]["note"]
        self.cut.append(note)
        error = self.answers.get(note, "")
        self.sql("UPDATE clips SET status = ?, error_text = ? WHERE id = ?", "error" if error else "exported", error, clip_id)

    def show(self, sid="s1", ended=NOW - 3600, marks=((600, "nvda"), (1800, "amd")), stamps=0, url=URL, started=NOW - 7200, ticked=0):
        self.sql("INSERT INTO shows (id, title, youtube_url, started_at, ended_at, timestamps_added) VALUES (?, ?, ?, ?, ?, ?)",
                 sid, "Power Hour", url, iso(started), iso(ended) if ended else None, ticked)
        for n, (sec, note) in enumerate(marks):
            self.sql("INSERT INTO show_entries (id, show_id, type, note, elapsed_seconds) VALUES (?, ?, 'clip', ?, ?)", f"{sid}m{n}", sid, note, sec)
        for n in range(stamps):
            self.sql("INSERT INTO show_entries (id, show_id, type, note, elapsed_seconds) VALUES (?, ?, 'timestamp', 'x', 5)", f"{sid}t{n}", sid)
        return sid

    def status(self, sid="s1"):
        return self.cutter.statuses().get(sid)

    def test_cuts_every_mark_once_when_youtube_is_ready(self):
        self.show()
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "amd"])
        self.real_downloads.assert_not_called()  # one at a time by the cutter, never all at once
        self.assertEqual((self.status()["state"], self.status()["text"]), ("done", "2 clips cut automatically."))
        self.assertEqual(self.sql("SELECT generated_session_id g FROM shows")[0]["g"], self.status()["session_id"])
        self.clock += 86400
        self.cutter.tick()
        self.assertEqual((len(self.cut), len(self.probes)), (2, 1))

    def test_waits_longer_each_time_while_youtube_is_processing(self):
        self.show(ended=NOW - 60)
        self.cutter.tick()
        self.assertEqual(self.probes, [], "never sooner than 20 minutes")
        self.assertIn("Waiting for YouTube", self.status()["text"])
        self.details = {**READY, "ready": False}
        gaps, last = [], None
        for _ in range(3000):
            self.clock += 60
            before = len(self.probes)
            self.cutter.tick()
            if len(self.probes) > before:
                gaps.append(round((self.clock - (last or self.clock)) / 60))
                last = self.clock
        self.assertEqual(gaps, [0, *ac.WAITS_MIN])
        self.assertEqual(self.status()["state"], "stopped")
        self.assertEqual(self.sql("SELECT * FROM sessions"), [], "nothing is created until YouTube is ready")

    def test_holds_out_for_full_quality_for_three_hours_only(self):
        self.details["full_quality"] = False
        self.show(ended=NOW - 3600)
        self.cutter.tick()
        self.assertEqual(self.cut, [])
        self.clock += 3 * 3600
        self.cutter.tick()
        self.assertEqual(len(self.cut), 2)

    def test_first_clip_tests_the_water_and_only_failures_are_tried_again(self):
        self.show(marks=((600, "nvda"), (1800, "amd"), (3000, "tsla")))
        self.answers["nvda"] = EARLY
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda"])
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda"], "waits first")
        self.answers.clear()
        self.clock += 21 * 60
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "nvda", "amd", "tsla"])
        self.assertEqual(self.status()["state"], "done")
        self.assertEqual(len(self.probes), 1)

    def test_a_block_stops_everything_until_he_asks_again(self):
        self.show(marks=((600, "nvda"), (1800, "amd"), (3000, "tsla")))
        self.answers["amd"] = BLOCKED
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "amd"])
        self.clock += 2 * 86400
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "amd"])
        self.assertEqual((self.status()["state"], self.status()["text"]), ("stopped", BLOCKED))
        self.answers.clear()
        self.cutter.again("s1")
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "amd", "amd", "tsla"])

    def test_a_block_on_one_show_holds_the_others_too(self):
        self.show("s1", marks=((600, "nvda"),), ended=NOW - 7000)
        self.show("s2", marks=((600, "amd"),), url=URL + "2")
        self.answers["nvda"] = BLOCKED
        self.cutter.tick()
        self.cutter.tick()
        self.assertEqual((self.cut, len(self.probes)), (["nvda"], 1))
        self.assertIn("blocking downloads on this Mac", self.status("s2")["text"])
        self.clock += ac.BLOCK_SEC + 60
        self.cutter.tick()
        self.assertEqual((self.cut, self.status("s1")["state"]), (["nvda", "amd"], "stopped"))

    def test_a_block_while_checking_stops_too(self):
        self.show()
        self.details = {"error": cc._classify_download_error("Sign in to confirm you're not a bot")}
        self.cutter.tick()
        self.clock += 86400
        self.cutter.tick()
        self.assertEqual((len(self.probes), self.status()["state"]), (1, "stopped"))

    def test_other_problems_get_three_tries(self):
        self.show(marks=((600, "nvda"),))
        self.answers["nvda"] = "Something odd"
        for _ in range(20):
            self.cutter.tick()
            self.clock += 3600
        self.assertEqual((len(self.cut), self.status()["state"]), (3, "stopped"))

    def test_every_download_message_is_sorted(self):
        for raw, kind in {"Invalid data found when processing input": "early", "unable to read cookies": "stop", "not a bot": "stop",
                          "HTTP Error 403: Forbidden": "stop", "HTTP Error 429": "stop", "n challenge": "stop", "Private video": "stop",
                          "No space left on device": "stop", "Requested format is not available": "early", "ERROR: odd": "other"}.items():
            self.assertEqual(ac.failure_kind(cc._classify_download_error(raw)), kind, raw)
        self.assertEqual(ac.failure_kind(EARLY), "early")
        self.assertEqual(ac.failure_kind("Command '['yt-dlp', '--cookies-from-browser', 'chrome']' timed out after 600 seconds"), "other")

    def test_older_streams_are_left_alone(self):
        self.show("old", ended=NOW - 2 * 86400)
        self.show("none", marks=())
        ac.start_from_now(only_if_new=True)
        self.cutter.tick()
        self.assertEqual((self.probes, self.cutter.statuses()), ([], {}))

    def test_can_cut_before_the_timestamps_are_ticked(self):
        self.show(stamps=2)
        self.assertIn("timestamps", self.status()["text"])
        al.save_auto_live_settings({"auto_cut_wait": False})
        self.assertNotIn("timestamps", self.status()["text"])
        self.cutter.tick()
        self.assertTrue(self.probes)

    def test_holds_for_his_timestamps_link_stream_and_disk(self):
        self.show(stamps=2)
        self.cutter.tick()
        self.assertIn("timestamps", self.status()["text"])
        self.sql("UPDATE shows SET timestamps_added = 1, youtube_url = ''")
        self.cutter.tick()
        self.assertIn("link", self.status()["text"])
        self.sql("UPDATE shows SET youtube_url = ?", URL)
        self.show("live", ended=None, marks=())
        self.cutter.tick()
        self.assertIn("finish streaming", self.status()["text"])
        self.sql("DELETE FROM shows WHERE id = 'live'")
        self.free = 5
        self.cutter.tick()
        self.assertIn("15 GB", self.status()["text"])
        self.assertEqual(self.probes, [])
        self.free = 50
        self.cutter.tick()
        self.assertEqual(len(self.cut), 2)

    def test_going_live_halfway_pauses_and_then_carries_on(self):
        self.show()
        real = self.pull

        def then_live(clip_id):
            real(clip_id)
            self.show("live", ended=None, marks=())

        self.cutter.download = lambda c, _u: then_live(c)
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda"])
        self.sql("UPDATE shows SET ended_at = ? WHERE id = 'live'", iso(self.clock))
        self.cutter.download = lambda c, _u: real(c)
        self.cutter.tick()
        self.assertEqual(self.cut, ["nvda", "amd"])

    def test_never_doubles_up_with_get_clips(self):
        self.show()
        self.sql("UPDATE shows SET generated_session_id = 'his'")
        self.cutter.tick()
        self.assertEqual((self.probes, self.status()), ([], None))
        self.sql("UPDATE shows SET generated_session_id = ''")

        def pressed_during_check(url):
            self.sql("UPDATE shows SET generated_session_id = 'his'")
            return dict(READY)

        self.cutter.probe = pressed_during_check
        self.cutter.tick()
        self.assertEqual((self.cut, self.sql("SELECT * FROM sessions")), ([], []))

    def test_get_clips_still_starts_right_away(self):
        self.show()
        r = self.web.post("/api/shows/s1/get-clips", json={"source": "url"}, base_url=BASE, headers={"Origin": BASE}).get_json()
        self.assertEqual(r["clip_count"], 2)
        for _ in range(100):
            if self.real_downloads.call_count == 2:
                break
            time.sleep(0.02)
        self.assertEqual(self.real_downloads.call_count, 2)
        self.cutter.tick()
        self.assertEqual(self.probes, [])

    def test_deleting_the_clips_does_not_bring_them_back(self):
        self.show()
        self.answers["nvda"] = EARLY
        self.cutter.tick()
        sid = self.status()["session_id"]
        self.assertEqual(self.web.delete(f"/api/sessions/{sid}", base_url=BASE, headers={"Origin": BASE}).status_code, 200)
        for _ in range(4):
            self.clock += 7200
            self.cutter.tick()
        self.assertEqual((self.cut, self.sql("SELECT * FROM sessions")), (["nvda"], []))

    def test_marks_line_up_with_the_video_and_close_ones_merge(self):
        self.show(marks=((600, "bmnr"), (700, "bmnr2"), (1800, "amd")), started=NOW - 7200 + 90)
        self.cutter.tick()
        clips = self.sql("SELECT note, center_seconds c, end_seconds - start_seconds d FROM clips ORDER BY start_seconds")
        self.assertEqual([(c["note"], c["c"], c["d"]) for c in clips], [("bmnr / bmnr2", 740, 400), ("amd", 1890, 300)])
        entries = [{"elapsed_seconds": 7100}]
        show = {"started_at": iso(NOW - 3600)}
        self.assertEqual(ac.video_offset(show, entries, READY), 0, "a shift past the end of the video can't be right")
        self.assertEqual(ac.video_offset(show, entries, {"duration": 7200}), 0)

    def test_switched_off_and_the_buttons(self):
        self.show()
        put = lambda **kw: self.web.put("/api/auto-live/settings", json=kw, base_url=BASE, headers={"Origin": BASE}).get_json()
        self.assertFalse(put(auto_cut=False)["settings"]["auto_cut"])
        self.cutter.tick()
        self.assertEqual((self.probes, self.status()), ([], None))
        put(auto_cut=True)
        self.assertGreater(self.sql("SELECT since FROM auto_cut_since")[0]["since"], NOW - 86400)
        self.sql("UPDATE auto_cut_since SET since = ?", NOW - 86400)
        post = lambda action: self.web.post("/api/shows/s1/auto-cut", json={"action": action}, base_url=BASE, headers={"Origin": BASE})
        self.assertEqual(post("skip").get_json()["auto_cut"]["state"], "skipped")
        self.cutter.tick()
        self.assertEqual(self.probes, [])
        self.assertEqual(self.web.get("/api/shows", base_url=BASE).get_json()["shows"][0]["auto_cut"]["state"], "skipped")
        self.assertEqual(post("again").get_json()["auto_cut"]["state"], "waiting")
        self.assertEqual(post("nope").status_code, 400)
        self.cutter.tick()
        self.assertEqual(len(self.cut), 2)
        self.assertEqual(self.web.get("/api/shows/s1", base_url=BASE).get_json()["auto_cut"]["state"], "done")

    def test_carries_on_after_the_app_was_closed(self):
        self.show()
        self.cutter.download = lambda c, _u: self.sql("UPDATE clips SET status = 'downloading' WHERE id = ?", c)
        self.answers["nvda"] = ""
        self.cutter._begin(self.cutter._rows()[0][0], 0)
        cc_db.init_db()  # what a restart does to clips that were in progress
        self.assertEqual({c["status"] for c in self.sql("SELECT status FROM clips")}, {"error"})
        self.cutter.tick()
        self.assertEqual((self.cut, self.status()["state"]), (["nvda", "amd"], "done"))

    def test_what_is_read_from_youtube(self):
        said = {"live_status": "was_live", "duration": 6850, "release_timestamp": 5, "requested_formats": [{"protocol": "https"}, {"protocol": "https"}]}
        run = lambda out="", err="", rc=0: patch.object(cc.subprocess, "run", return_value=SimpleNamespace(returncode=rc, stdout=out, stderr=err))
        with run(json.dumps(said)):
            self.assertEqual(cc._probe_finished_stream(URL), {"ready": True, "full_quality": True, "duration": 6850, "release_timestamp": 5})
        with run(json.dumps({**said, "live_status": "post_live", "requested_formats": [{"protocol": "m3u8_native"}]})):
            got = cc._probe_finished_stream(URL)
            self.assertEqual((got["ready"], got["full_quality"]), (False, False))
        with run(err="HTTP Error 429", rc=1):
            self.assertEqual(ac.failure_kind(cc._probe_finished_stream(URL)["error"]), "stop")

    def test_no_folder_pops_up_for_automatic_clips(self):
        self.show()
        self.cutter.tick()
        sid = self.status()["session_id"]
        clip = self.sql("SELECT id FROM clips")[0]["id"]
        with patch.object(cc, "export_clip"), patch.object(cc.subprocess, "Popen") as popen:
            cc._finish_clip(clip, sid)
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
