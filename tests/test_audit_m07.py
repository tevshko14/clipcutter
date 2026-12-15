from pathlib import Path
import threading
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
import cc_color as col


class ColorCancellation(unittest.TestCase):
    def test_cached_switch_stops_previous(self):
        with TemporaryDirectory() as d, patch.dict(col._PREBAKE_BY_SRC, {}, clear=True):
            src, cache = Path(d)/"source.mp4", Path(d)/"cached.mp4"
            src.touch()
            cache.write_bytes(b"x"*60000)
            event = threading.Event()
            col._PREBAKE_BY_SRC[str(src.resolve())] = {"cancel_event":event, "look_id":"look2"}
            with patch.object(col, "_graded_output_path", return_value=cache):
                self.assertTrue(col.start_background_prebake(src,col.DEFAULT_COLOR_LOOK)["cached"])
            self.assertTrue(event.is_set())

    def test_software_cancellation(self):
        with TemporaryDirectory() as d:
            src = Path(d)/"source.mp4"
            src.touch()
            with patch.object(col,"_run_ffmpeg_with_progress",side_effect=[(1,"unavailable"),(-2,"cancelled")]), \
                 patch.object(col,"ffmpeg_color_filter",return_value="null"), patch.object(col,"_probe_duration_sec",return_value=1):
                with self.assertRaisesRegex(RuntimeError,"Color grade cancelled"):
                    col.render_graded_video_if_needed(src,col.DEFAULT_COLOR_LOOK,out_dir=d)
