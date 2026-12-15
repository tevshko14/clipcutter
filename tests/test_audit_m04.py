import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import cc_short_video as sv


class RenderKeys(unittest.TestCase):
    def test_same_size_and_mtime_new_pixels(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root/"src").mkdir()
            p = root/"src"/"template.tsx"
            p.write_text("A")
            st = p.stat()
            old = sv._short_remotion_src_fingerprint(root)
            p.write_text("B")
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
            new = sv._short_remotion_src_fingerprint(root)
            for frame in (None, 45):
                self.assertNotEqual(sv._short_asset_key(old, {}, frame), sv._short_asset_key(new, {}, frame))
            self.assertNotEqual(sv._short_asset_key(new, {}, 0), sv._short_asset_key(new, {}, 1))
