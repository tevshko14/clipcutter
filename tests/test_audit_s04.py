import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import clipcutter as cc


class AssetPolicy(unittest.TestCase):
    def test_isolated_image_collections(self):
        with TemporaryDirectory() as d, patch.object(cc, "APP_DIR", Path(d)/"assets"), patch.object(cc.tlab, "_neon_dir", return_value=Path(d)/"brand"):
            root = cc.APP_DIR
            root.mkdir()
            other = Path(d)/"assets-old"
            other.mkdir()
            for directory in (root, other):
                (directory/"img.png").touch()
            self.assertEqual(cc._thumb_studio_allowed_path(str(root/"img.png")), (root/"img.png").resolve())
            self.assertIsNone(cc._thumb_studio_allowed_path(str(other/"img.png")))
            (root/"link.png").symlink_to(other/"img.png")
            self.assertIsNone(cc._thumb_studio_allowed_path(str(root/"link.png")))
