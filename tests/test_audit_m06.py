import unittest
from unittest.mock import patch
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import cc_short_video as sv


class Publish(unittest.TestCase):
    def test_failed_and_successful_replacement(self):
        with TemporaryDirectory() as d:
            output = Path(d)/"ready.mp4"
            output.write_bytes(b"previous")
            def encode(cmd, **kwargs):
                Path(cmd[-1]).write_bytes(b"replacement")
                return subprocess.CompletedProcess(cmd, 0)
            with patch.object(sv.subprocess,"run",side_effect=encode), patch.object(sv,"_probe_media") as probe:
                probe.return_value = dict(width=1,height=1,duration=0)
                with self.assertRaises(RuntimeError):
                    sv._publish_short(["ffmpeg",str(output)], output)
                self.assertEqual(output.read_bytes(), b"previous")
                self.assertEqual(list(Path(d).iterdir()), [output])
                probe.return_value = dict(width=1080,height=1920,duration=2)
                sv._publish_short(["ffmpeg",str(output)], output)
                self.assertEqual(output.read_bytes(), b"replacement")
