import unittest
import subprocess
import shutil
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
import cc_shorts as sh


class ResolveExport(unittest.TestCase):
    def test_reexport_ignores_stale_captions(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mp4, clean, old, exact = [root/f for f in ("final.mp4","base.mp4","old.mov","exact.mov")]
            for path in (mp4, clean, old, exact):
                path.touch()
            meta = {"resolve_base": str(clean), "resolve_captions": str(exact)}
            base, cap = sh._resolve_xml_tracks(meta, mp4)
            xml = sh.export_short_fcpxml(base_video_path=base, v3_captions_mov=cap,
                                          duration_sec=1, out_fcpxml=root/"test.fcpxml")
            refs = ET.parse(xml).findall(".//media-rep")
            self.assertEqual([r.get("src").split("/")[-1] for r in refs], ["base.mp4","exact.mov"])
            exact.unlink()
            self.assertEqual(sh._resolve_xml_tracks(meta, mp4), (mp4, None))
            self.assertEqual(sh._resolve_xml_tracks({}, mp4), (mp4, None))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg missing")
    def test_padding_preserves_alpha_and_position(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            strip = root/"strip.mov"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=1080x300:r=30",
                            "-frames:v","1","-c:v","prores_ks","-profile:v","4444","-pix_fmt","yuva444p10le",str(strip)],check=True)
            cap = sh._export_caption_asset({"caption_strip":str(strip),"caption_strip_y":1200},root/"final.mp4")
            alpha = subprocess.check_output(["ffmpeg","-v","error","-i",str(cap),"-vf","alphaextract",
                                             "-pix_fmt","gray","-f","rawvideo","-"])
            self.assertEqual(len(alpha),1080*1920)
            self.assertLess(alpha[100*1080],24)
            self.assertGreater(alpha[1250*1080],230)
            self.assertLess(alpha[1700*1080],24)
