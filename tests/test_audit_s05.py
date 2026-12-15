from pathlib import Path
import unittest


class FrameContract(unittest.TestCase):
    def test_builder_and_window_pair(self):
        root = Path(__file__).resolve().parents[1]
        shell = (root/"frontend/src/App.jsx").read_text()
        legacy = (root/"index.html").read_text()
        for text in (shell, legacy):
            self.assertIn("ev.origin !== window.location.origin", text)
            self.assertNotIn("}, '*')", text)
        self.assertIn("ev.source !== legacyRef.current.contentWindow", shell)
        self.assertIn("ev.source !== window.parent", legacy)
        self.assertRegex(legacy, r"source: 'cc-legacy',\s+action: 'editMotionCueInBuilder'")
