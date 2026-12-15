import unittest
import sys
import cc_color as color


class Progress(unittest.TestCase):
    def test_large_diagnostics_and_progress(self):
        seen = []
        child = "import sys; sys.stderr.write('warning\\n'*40000); print('out_time_us=1000000'); print('end', file=sys.stderr, flush=True); sys.exit(2)"
        rc, tail = color._run_ffmpeg_with_progress([sys.executable, "-c", child], 2.0, "fixture", "raw",
                                                   progress_cb=lambda pct, eta: seen.append(pct))
        self.assertEqual(rc, 2)
        self.assertEqual(seen, [50])
        self.assertIn('end', tail)
        self.assertLess(len(tail), 25000)
