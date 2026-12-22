"""Stops `unittest discover` from running the suite against the live app. Discovery loads this file first."""
import os
import sys

if os.environ.get("CLIPCUTTER_TESTS_ISOLATED") != "1":
    print("These tests change the live ClipCutter database and files. Run them with:\n"
          "    ~/.clipcutter/venv/bin/python tests/run_isolated.py [test modules]", file=sys.stderr, flush=True)
    os._exit(2)  # discovery catches SystemExit and carries on with the other files
