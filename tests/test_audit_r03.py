from pathlib import Path
import unittest
import json


class RemotionDependencies(unittest.TestCase):
    def test_direct_and_locked(self):
        folder = Path(__file__).resolve().parents[1]/"motion_engine"
        deps = json.loads((folder/"package.json").read_text())["dependencies"]
        packages = json.loads((folder/"package-lock.json").read_text())["packages"]
        self.assertEqual(packages[""]["dependencies"],deps)
        ws = packages["node_modules/ws"]["version"]
        self.assertGreaterEqual(tuple(int(part) for part in ws.split(".")), (8, 23, 0))
        for name in ("remotion","@remotion/player","@remotion/renderer","@remotion/cli"):
            self.assertEqual(deps[name],deps["remotion"])
            locked = packages["node_modules/"+name]
            self.assertEqual(locked["version"],deps[name])
            self.assertTrue(locked["integrity"].startswith("sha512-"))
