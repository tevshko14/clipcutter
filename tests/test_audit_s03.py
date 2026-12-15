from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import cc_config as cfg


class ConfigWrites(unittest.TestCase):
    def test_failed_write_keeps_previous_bytes(self):
        with TemporaryDirectory() as d, patch.object(cfg, "CONFIG_PATH", Path(d) / "settings.json"):
            cfg.save_config({"marker": 1})
            path = cfg.CONFIG_PATH
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            before = path.read_bytes()
            with self.assertRaises(TypeError):
                cfg.save_config({"bad": object()})
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(d).iterdir()), [path])
            path.chmod(0o644)
            self.assertEqual(cfg.load_config()["marker"], 1)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
