import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import clipcutter as cc


class Checkpoint(unittest.TestCase):
    def test_requires_complete_matching_probe(self):
        with TemporaryDirectory() as d:
            src, ck = Path(d)/"a.mp4", Path(d)/"a_cfr.mp4"
            src.touch()
            ck.touch()
            info = dict(duration=90, fps=60, width=1280, height=720, is_vfr=False)
            with patch.object(cc,"snipcut_probe",side_effect=[info,dict(info,duration=2)]):
                self.assertIsNone(cc._snipcut_checkpoint(ck, src))
            with patch.object(cc,"snipcut_probe",return_value=info):
                self.assertEqual(cc._snipcut_checkpoint(ck, src),60)
            with patch.object(cc,"snipcut_probe",side_effect=RuntimeError("incomplete")):
                self.assertIsNone(cc._snipcut_checkpoint(ck, src))
