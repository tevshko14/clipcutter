import unittest
from pathlib import Path
import subprocess


class Deploy(unittest.TestCase):
    def test_unknown_option_stops_early(self):
        code = (Path(__file__).resolve().parents[1] / "deploy.sh").read_text()
        # Only execute the argument parser, never a deploy.
        prefix = code.split('echo "====', 1)[0]
        self.assertIn("Unknown option", prefix)
        for option, status in (("--check-only",0),("--check-olny",64)):
            proc = subprocess.run(["bash","-c",prefix,"parser",option],capture_output=True)
            self.assertEqual(proc.returncode,status)

    def test_health_payloads_with_local_stub(self):
        code = (Path(__file__).resolve().parents[1] / "deploy.sh").read_text()
        body = code[code.index("check_clipcutter_health()"):code.index("for _ in $(seq 1 30)")]
        script = 'curl() { printf "%s" "$PAYLOAD"; return "$STATUS"; }\n' + body + '\ncheck_clipcutter_health /fixture'
        for payload, status, ok in [('{"ok":true}',0,True),('{"ok":false}',0,False),("html",0,False),('{"ok":true}',22,False)]:
            import os
            proc = subprocess.run(["bash","-o","pipefail","-c",script],env=dict(os.environ,PAYLOAD=payload,STATUS=str(status)))
            self.assertEqual(proc.returncode==0,ok)
