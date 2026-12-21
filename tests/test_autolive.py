import datetime as dt
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_autolive as al
import cc_config
import cc_db
import cc_whatsapp as wa
import clipcutter as cc


class AutoLiveLifecycleTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self._cfg_path = Path(self._tmp.name) / "config.json"
        self._db_path = Path(self._tmp.name) / "clipcutter.db"
        self._orig_cfg = cc_config.CONFIG_PATH
        self._orig_cc_cfg = cc.CONFIG_PATH
        self._orig_db = cc_db.DB_PATH
        self._orig_cc_db = cc.DB_PATH
        cc_config.CONFIG_PATH = self._cfg_path
        cc.CONFIG_PATH = self._cfg_path
        cc_db.DB_PATH = self._db_path
        cc.DB_PATH = self._db_path
        cc_db.init_db()
        al.ensure_tables()
        wa.ensure_tables()
        self.ctrl = al.AutoLiveController()
        self.client = cc.app.test_client()
        self.base = "http://127.0.0.1:5557"
        self.headers = {"Origin": self.base}

    def tearDown(self):
        cc_config.CONFIG_PATH = self._orig_cfg
        cc.CONFIG_PATH = self._orig_cc_cfg
        cc_db.DB_PATH = self._orig_db
        cc.DB_PATH = self._orig_cc_db
        self._tmp.cleanup()

    def test_stage_start_with_exact_timestamp_and_two_strike_auto_end(self):
        now = 1797622245.0  # 45s after 2:30 PM EST
        exact_start = 1797622200  # 2:30:00 PM EST

        # 1. Upcoming stream auto-stages as `pre`
        up = [{
            "video_id": "vfBZoUytlm8",
            "title": "GREEN QUAD WITCHING DAY | POWER HOUR",
            "url": "https://www.youtube.com/watch?v=vfBZoUytlm8",
            "live_status": "is_upcoming",
            "scheduled_ts": exact_start,
        }]
        res1 = self.ctrl.sync_from_streams(up, now_ts=now - 600)
        self.assertEqual(len(res1["staged"]), 1)
        show_id = res1["staged"][0]["show_id"]

        # Re-scanning upcoming does NOT duplicate
        res1b = self.ctrl.sync_from_streams(up, now_ts=now - 300)
        self.assertEqual(len(res1b["staged"]), 0)

        # 2. Broadcast flips to is_live -> auto-starts same show with YouTube's exact release_timestamp!
        live = [{**up[0], "live_status": "is_live"}]
        prompter_opened = []
        res2 = self.ctrl.sync_from_streams(
            live,
            settings={"enabled": True, "auto_stage": True, "auto_end": True, "auto_prompter": True},
            detail_fetcher=lambda _u: {"release_timestamp": exact_start},
            prompter_opener=prompter_opened.append,
            now_ts=now,
        )
        self.assertEqual(len(res2["started"]), 1)
        self.assertEqual(res2["started"][0]["show_id"], show_id)
        expected_iso = dt.datetime.fromtimestamp(exact_start, tz=dt.timezone.utc).isoformat()
        self.assertEqual(res2["started"][0]["started_at"], expected_iso)
        self.assertEqual(prompter_opened, ["https://www.youtube.com/live_chat?v=vfBZoUytlm8&is_popout=1"])

        # 3. First was_live strike does NOT end yet (transient-hiccup protection)
        ended_snap = [{**up[0], "live_status": "was_live"}]
        res3a = self.ctrl.sync_from_streams(ended_snap, now_ts=now + 3600)
        self.assertEqual(len(res3a["ended"]), 0)

        # Second consecutive was_live confirms and auto-ends cleanly
        res3b = self.ctrl.sync_from_streams(ended_snap, now_ts=now + 3630)
        self.assertEqual(len(res3b["ended"]), 1)
        self.assertEqual(res3b["ended"][0]["show_id"], show_id)

        # 4. Never resurrects an already-ended show even if stale is_live appears
        res4 = self.ctrl.sync_from_streams(live, now_ts=now + 3700)
        self.assertEqual(len(res4["started"]), 0)

    def test_deleted_show_is_ignored_and_not_restaged(self):
        up = [{
            "video_id": "abc12345678",
            "title": "Test Show",
            "url": "https://www.youtube.com/watch?v=abc12345678",
            "live_status": "is_upcoming",
        }]
        staged = self.ctrl.sync_from_streams(up)
        show_id = staged["staged"][0]["show_id"]

        # Delete via API -> marks video_id ignored
        r = self.client.delete(f"/api/shows/{show_id}", base_url=self.base, headers=self.headers)
        self.assertEqual(r.status_code, 200)

        # Next scan must NOT re-stage it
        res2 = self.ctrl.sync_from_streams(up)
        self.assertEqual(len(res2["staged"]), 0)

    def test_adaptive_polling_tightens_near_scheduled_start(self):
        now = time.time()
        far = [{"live_status": "is_upcoming", "scheduled_ts": int(now + 3600)}]
        near = [{"live_status": "is_upcoming", "scheduled_ts": int(now + 300)}]
        self.assertEqual(al.compute_next_poll_seconds(far, default_interval_min=5, now_ts=now), 300)
        self.assertEqual(al.compute_next_poll_seconds(near, default_interval_min=5, now_ts=now), 30)
        self.assertEqual(al.compute_next_poll_seconds([], default_interval_min=5, has_active_live_show=True, now_ts=now), 30)

    def test_auto_live_api_endpoints(self):
        r = self.client.get("/api/auto-live/status", base_url=self.base)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["settings"]["enabled"])

        r2 = self.client.put(
            "/api/auto-live/settings",
            base_url=self.base,
            headers=self.headers,
            json={"auto_prompter": True, "auto_end": False},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.get_json()["settings"]["auto_prompter"])
        self.assertFalse(r2.get_json()["settings"]["auto_end"])

    def test_match_best_stream_and_auto_attach_blank_url(self):
        streams = [
            {"video_id": "ph123456789", "title": "GREEN QUAD WITCHING DAY | POWER HOUR", "url": "https://www.youtube.com/watch?v=ph123456789", "live_status": "was_live"},
            {"video_id": "b4123456789", "title": "Pre-Market RED After MU Results | B4TB", "url": "https://www.youtube.com/watch?v=b4123456789", "live_status": "was_live"},
        ]
        m_b4 = al.match_best_stream(streams, show_title="B4TB Dec 18", prefer_active=False)
        self.assertEqual(m_b4["video_id"], "b4123456789")
        m_ph = al.match_best_stream(streams, show_title="Power Hour Dec 18", prefer_active=False)
        self.assertEqual(m_ph["video_id"], "ph123456789")

        # Manually created live show without youtube_url gets URL auto-attached when is_live appears
        r_create = self.client.post("/api/shows", base_url=self.base, headers=self.headers, json={"title": "Power Hour Dec 18", "youtube_url": ""})
        sid = r_create.get_json()["show_id"]
        self.client.post(f"/api/shows/{sid}/go-live", base_url=self.base, headers=self.headers, json={})

        self.ctrl.sync_from_streams([{
            "video_id": "live1234567",
            "title": "Market Rally | POWER HOUR",
            "url": "https://www.youtube.com/watch?v=live1234567",
            "live_status": "is_live",
        }])
        show = self.client.get(f"/api/shows/{sid}", base_url=self.base).get_json()
        self.assertEqual(show["youtube_url"], "https://www.youtube.com/watch?v=live1234567")

        # /api/shows/youtube-streams returns streams + best_match
        with patch.object(wa, "scan_youtube_streams", return_value=(streams, "")):
            r_list = self.client.get("/api/shows/youtube-streams?title=B4TB%20Dec%2018&state=ended&refresh=1", base_url=self.base)
            self.assertEqual(r_list.status_code, 200)
            body = r_list.get_json()
            self.assertTrue(body["ok"])
            self.assertEqual(body["best_match"]["video_id"], "b4123456789")


if __name__ == "__main__":
    unittest.main()
