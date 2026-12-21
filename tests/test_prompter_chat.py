import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cc_config
import cc_prompter as pm
import clipcutter as cc


class PrompterChatUnitTests(unittest.TestCase):
    def test_normalize_settings_clamps_bounds(self):
        cfg = pm.normalize_settings({
            "zoom": 999,
            "margin_x": -10,
            "mirror_h": 1,
            "flip_v": False,
            "url": "  https://streamyard.com/abc  ",
        })
        self.assertEqual(cfg["zoom"], 260)
        self.assertEqual(cfg["margin_x"], 0)
        self.assertTrue(cfg["mirror_h"])
        self.assertFalse(cfg["flip_v"])
        self.assertEqual(cfg["url"], "https://streamyard.com/abc")

        low = pm.normalize_settings({"zoom": 10, "margin_x": 99})
        self.assertEqual(low["zoom"], 70)
        self.assertEqual(low["margin_x"], 25)

    def test_youtube_id_and_chat_url(self):
        vid = "dQw4w9WgXcQ"
        for url in (
            f"https://www.youtube.com/watch?v={vid}&t=12",
            f"https://youtube.com/live/{vid}?feature=share",
            f"https://youtu.be/{vid}",
            f"youtube.com/watch?v={vid}",
        ):
            self.assertEqual(pm.extract_youtube_video_id(url), vid)
            self.assertEqual(
                pm.youtube_live_chat_url(url),
                f"https://www.youtube.com/live_chat?v={vid}&is_popout=1",
            )
        self.assertEqual(pm.extract_youtube_video_id("https://streamyard.com/abc"), "")

    def test_validate_chat_url(self):
        # Empty falls back to built-in calibration preview
        url, err = pm.validate_chat_url("")
        self.assertIsNone(err)
        self.assertEqual(url, pm.LOCAL_CALIBRATION_URL)

        # StreamYard pop-out chat link preserved verbatim
        sy = "https://streamyard.com/broadcasts/123/comments?token=xyz"
        url, err = pm.validate_chat_url(sy)
        self.assertIsNone(err)
        self.assertEqual(url, sy)

        # Bare domain auto-prefixed with https://
        url, err = pm.validate_chat_url("streamyard.com/dashboard")
        self.assertIsNone(err)
        self.assertEqual(url, "https://streamyard.com/dashboard")

        # YouTube watch URL auto-converts to pop-out live chat
        url, err = pm.validate_chat_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertIsNone(err)
        self.assertEqual(url, "https://www.youtube.com/live_chat?v=dQw4w9WgXcQ&is_popout=1")

        # Dangerous schemes rejected
        for bad in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,hi", "not a url"):
            _, err = pm.validate_chat_url(bad)
            self.assertIsNotNone(err)

    def test_pick_target_display_prefers_elgato_prompter(self):
        displays = [
            {"index": 0, "name": "Built-in Retina Display", "width": 1512, "height": 982, "x": 0, "y": 0, "is_primary": True, "is_prompter": False},
            {"index": 1, "name": "HP E243", "width": 1920, "height": 1080, "x": 1512, "y": 0, "is_primary": False, "is_prompter": False},
            {"index": 2, "name": "Elgato Prom.", "width": 1024, "height": 600, "x": 488, "y": 982, "is_primary": False, "is_prompter": True},
        ]
        # Default auto picks Elgato Prompter
        picked = pm.pick_target_display(displays)
        self.assertEqual(picked["name"], "Elgato Prom.")

        # Explicit saved preference wins when connected
        picked_pref = pm.pick_target_display(displays, preferred_name="HP E243")
        self.assertEqual(picked_pref["name"], "HP E243")

        # Disconnected preference falls back cleanly to Elgato Prompter
        picked_fb = pm.pick_target_display(displays, preferred_name="Missing Monitor")
        self.assertEqual(picked_fb["name"], "Elgato Prom.")

    def test_injection_js_contains_transforms_and_hud(self):
        js = pm.build_injection_js(
            {"mirror_h": True, "flip_v": True, "zoom": 160, "margin_x": 8, "pure_black": True, "clean_mode": True, "show_timer": True},
            {"live": True, "label": "12:34", "title": "Fiesta Friday"},
        )
        self.assertIn("scaleX(-1)", js)
        self.assertIn("scaleY(-1)", js)
        self.assertIn('"zoom": 160', js)
        self.assertIn("12:34", js)
        self.assertIn("cc-prompter-style", js)


class PrompterChatApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self._cfg_path = Path(self._tmp.name) / "config.json"
        self._orig_cfg_path = cc_config.CONFIG_PATH
        cc_config.CONFIG_PATH = self._cfg_path
        cc.CONFIG_PATH = self._cfg_path
        self.client = cc.app.test_client()
        self.base = "http://127.0.0.1:5557"
        self.headers = {"Origin": self.base}

    def tearDown(self):
        pm.prompter.close_window()
        cc_config.CONFIG_PATH = self._orig_cfg_path
        cc.CONFIG_PATH = self._orig_cfg_path
        self._tmp.cleanup()

    def test_calibration_page_and_status_and_settings(self):
        r = self.client.get("/prompter-chat", base_url=self.base)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"ELGATO PROMPTER", r.data)

        r = self.client.get("/api/prompter-chat/status", base_url=self.base)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("settings", data)
        self.assertIn("displays", data)
        self.assertFalse(data["open"])

        r = self.client.put(
            "/api/prompter-chat/settings",
            base_url=self.base,
            headers=self.headers,
            json={"mirror_h": True, "zoom": 155, "margin_x": 8},
        )
        self.assertEqual(r.status_code, 200)
        st = r.get_json()
        self.assertTrue(st["settings"]["mirror_h"])
        self.assertEqual(st["settings"]["zoom"], 155)
        self.assertEqual(st["settings"]["margin_x"], 8)

    def test_open_paste_youtube_and_close_with_mock_webview(self):
        fake_win = MagicMock()
        fake_win.uid = "child_test"
        fake_win.events = SimpleNamespace(loaded=MagicMock(), closed=MagicMock())
        fake_wv = MagicMock()
        fake_wv.windows = [fake_win]
        fake_wv.screens = []
        fake_wv.create_window.return_value = fake_win

        with patch.dict("sys.modules", {"webview": fake_wv}), \
             patch.object(pm, "list_displays", return_value=[
                 {"index": 0, "name": "Elgato Prom.", "width": 1024, "height": 600, "x": 488, "y": 982, "is_primary": False, "is_prompter": True}
             ]):
            r = self.client.post(
                "/api/prompter-chat/open",
                base_url=self.base,
                headers=self.headers,
                json={"url": "https://streamyard.com/broadcasts/abc/comments"},
            )
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertTrue(body["ok"])
            self.assertTrue(body["open"])
            self.assertEqual(body["current_url"], "https://streamyard.com/broadcasts/abc/comments")

            # YouTube shortcut converts watch URL to live_chat pop-out
            r2 = self.client.post(
                "/api/prompter-chat/youtube",
                base_url=self.base,
                headers=self.headers,
                json={"youtube_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(
                r2.get_json()["current_url"],
                "https://www.youtube.com/live_chat?v=dQw4w9WgXcQ&is_popout=1",
            )

            # Paste & Go reads clipboard
            with patch.object(pm, "read_clipboard_text", return_value="https://streamyard.com/chat/token123"):
                r3 = self.client.post("/api/prompter-chat/paste-and-open", base_url=self.base, headers=self.headers, json={})
                self.assertEqual(r3.status_code, 200)
                self.assertEqual(r3.get_json()["current_url"], "https://streamyard.com/chat/token123")

            # Close destroys cleanly
            r4 = self.client.post("/api/prompter-chat/close", base_url=self.base, headers=self.headers, json={})
            self.assertEqual(r4.status_code, 200)
            self.assertFalse(r4.get_json()["open"])


if __name__ == "__main__":
    unittest.main()
