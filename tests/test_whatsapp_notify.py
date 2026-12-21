import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cc_config
import cc_db
import cc_whatsapp as wa
import clipcutter as cc


class WhatsAppUnitTests(unittest.TestCase):
    def test_normalize_settings_validates_fields(self):
        cfg = wa.normalize_settings({
            "enabled": True,
            "channel_url": "youtube.com/@Funofinvesting/streams",
            "group_jid": "120363012345678901@g.us",
            "group_name": "Mod Squad",
            "poll_interval_min": 1,
        })
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["channel_url"], "https://youtube.com/@Funofinvesting/streams")
        self.assertEqual(cfg["group_jid"], "120363012345678901@g.us")
        self.assertEqual(cfg["poll_interval_min"], 2)  # clamped min

        bad = wa.normalize_settings({
            "channel_url": "javascript:alert(1)",
            "group_jid": "not-a-valid-jid",
            "poll_interval_min": 999,
        })
        self.assertEqual(bad["channel_url"], wa.DEFAULT_CHANNEL_STREAMS_URL)
        self.assertEqual(bad["group_jid"], "")
        self.assertEqual(bad["poll_interval_min"], 60)  # clamped max

    def test_format_stream_message(self):
        msg = wa.format_stream_message({
            "title": "GREEN QUAD WITCHING DAY | POWER HOUR",
            "url": "https://www.youtube.com/watch?v=vfBZoUytlm8",
            "live_status": "is_upcoming",
            "scheduled_ts": 1797622200,
        })
        self.assertIn("GREEN QUAD WITCHING DAY | POWER HOUR", msg)
        self.assertIn("https://www.youtube.com/watch?v=vfBZoUytlm8", msg)
        self.assertIn("🗓", msg)

        # Safe with unknown braces in custom template
        msg2 = wa.format_stream_message(
            {"title": "Test Live", "url": "https://youtu.be/abc12345678", "live_status": "is_live"},
            template="LIVE {status}: {title} {unknown_placeholder} {url}",
        )
        self.assertIn("LIVE LIVE NOW: Test Live {unknown_placeholder}", msg2)

    def test_scan_youtube_streams_filters_only_upcoming_and_live(self):
        fake_lines = "\n".join([
            json.dumps({"id": "up123456789", "title": "Upcoming Show", "live_status": "is_upcoming", "url": "https://www.youtube.com/watch?v=up123456789"}),
            json.dumps({"id": "lv123456789", "title": "Live Now Show", "live_status": "is_live", "url": "https://www.youtube.com/watch?v=lv123456789"}),
            json.dumps({"id": "od123456789", "title": "Old VOD", "live_status": "was_live", "url": "https://www.youtube.com/watch?v=od123456789"}),
        ])
        fake_res = SimpleNamespace(returncode=0, stdout=fake_lines, stderr="")
        with patch("cc_whatsapp.subprocess.run", return_value=fake_res):
            streams, err = wa.scan_youtube_streams("https://www.youtube.com/@Funofinvesting/streams")
        self.assertEqual(err, "")
        self.assertEqual([s["video_id"] for s in streams], ["up123456789", "lv123456789"])


class WhatsAppApiAndDedupTests(unittest.TestCase):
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
        wa.ensure_tables()
        self.client = cc.app.test_client()
        self.base = "http://127.0.0.1:5557"
        self.headers = {"Origin": self.base}

    def tearDown(self):
        cc_config.CONFIG_PATH = self._orig_cfg
        cc.CONFIG_PATH = self._orig_cc_cfg
        cc_db.DB_PATH = self._orig_db
        cc.DB_PATH = self._orig_cc_db
        self._tmp.cleanup()

    def test_settings_and_deduplicated_auto_notify(self):
        r = self.client.put(
            "/api/whatsapp/settings",
            base_url=self.base,
            headers=self.headers,
            json={
                "enabled": True,
                "group_jid": "120363999999999999@g.us",
                "group_name": "FOI Moderators",
                "poll_interval_min": 5,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["settings"]["group_name"], "FOI Moderators")

        fake_stream = [{
            "video_id": "vfBZoUytlm8",
            "title": "GREEN QUAD WITCHING DAY | POWER HOUR",
            "url": "https://www.youtube.com/watch?v=vfBZoUytlm8",
            "live_status": "is_upcoming",
            "scheduled_ts": 1797622200,
        }]
        sent_payloads = []

        def fake_send(jid, text):
            sent_payloads.append((jid, text))
            return {"ok": True, "message_id": "msg_1"}

        with patch.object(wa, "scan_youtube_streams", return_value=(fake_stream, "")), \
             patch.object(wa.whatsapp, "send_text", side_effect=fake_send):
            # First poll sends once
            r1 = self.client.post(
                "/api/whatsapp/check-now",
                base_url=self.base,
                headers=self.headers,
                json={"send_new": True},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.get_json()["sent_count"], 1)
            self.assertEqual(len(sent_payloads), 1)
            self.assertEqual(sent_payloads[0][0], "120363999999999999@g.us")
            self.assertIn("GREEN QUAD WITCHING DAY", sent_payloads[0][1])

            # Second poll with same video_id (even after flipping to is_live) MUST NOT double-send
            fake_stream[0]["live_status"] = "is_live"
            r2 = self.client.post(
                "/api/whatsapp/check-now",
                base_url=self.base,
                headers=self.headers,
                json={"send_new": True},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.get_json()["sent_count"], 0)
            self.assertEqual(len(sent_payloads), 1)

    def test_send_test_endpoint(self):
        self.client.put(
            "/api/whatsapp/settings",
            base_url=self.base,
            headers=self.headers,
            json={"group_jid": "120363999999999999@g.us", "group_name": "FOI Moderators"},
        )
        with patch.object(wa.whatsapp, "send_text", return_value={"ok": True, "message_id": "t1"}) as mock_send:
            r = self.client.post("/api/whatsapp/send-test", base_url=self.base, headers=self.headers, json={})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.get_json()["ok"])
            mock_send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
