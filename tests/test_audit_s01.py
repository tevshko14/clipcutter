import unittest
from unittest.mock import patch
import clipcutter as cc


class DesktopPolicy(unittest.TestCase):
    def test_desktop_and_proxy(self):
        with patch.dict(cc.app.config, TESTING=False):
            for host in ("127.0.0.1:5557", "localhost:5173"):
                base = "http://" + host
                with cc.app.test_request_context("/", base_url=base, method="POST", headers={"Origin": base}):
                    self.assertIsNone(cc._check_desktop_origin())
            with cc.app.test_request_context("/", base_url="http://127.0.0.1:5557"):
                self.assertIsNone(cc._check_desktop_origin())

    def test_policy_denials(self):
        base = "http://127.0.0.1:5557"
        with patch.dict(cc.app.config, TESTING=False):
            for host, headers in [(base, {}), (base, {"Origin": "null"}), (base, {"Origin": "https://example.invalid"}),
                                  (base, {"Sec-Fetch-Site": "cross-site"}), ("http://example.invalid", {})]:
                with cc.app.test_request_context("/", base_url=host, method="POST", headers=headers):
                    self.assertEqual(cc._check_desktop_origin()[1], 403)
