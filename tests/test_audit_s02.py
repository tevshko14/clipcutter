import unittest
from unittest.mock import patch
import clipcutter as cc


class SettingsContract(unittest.TestCase):
    def test_roundtrip(self):
        keys = [k for k in cc.DEFAULT_CONFIG if k.endswith("_api_key")] + ["api_key"]
        self.assertEqual(len(keys), 6)
        cfg = {**cc.DEFAULT_CONFIG, **dict.fromkeys(keys, "fixture-only-secret")}
        with patch.object(cc, "load_config", side_effect=lambda: dict(cfg)), patch.object(cc, "save_config", side_effect=cfg.update):
            client = cc.app.test_client()
            base = "http://127.0.0.1:5557"
            for method, data in (("GET", None), ("PUT", dict.fromkeys(keys, ""))):
                r = client.open("/api/config", method=method, base_url=base, headers={"Origin": base}, json=data)
                self.assertEqual(r.status_code, 200)
                self.assertNotIn(b"fixture-only-secret", r.data)
                self.assertTrue(all(cfg[k] for k in keys))
            client.put("/api/config", base_url=base, headers={"Origin": base},
                       json={"clear_keys": [keys[0]], keys[1]: "changed"})
            self.assertEqual(cfg[keys[0]], "")
            self.assertEqual(cfg[keys[1]], "changed")

    def test_blank_draft_retains_value(self):
        data = {"k": "existing"}
        cc._update_secret(data, {"k": ""}, "k")
        self.assertEqual(data["k"], "existing")
