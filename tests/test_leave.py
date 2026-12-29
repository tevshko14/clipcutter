"""Where viewers leave, with a made-up channel and a made-up Google."""

import datetime as dt
import json
import socket
import stat
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

import cc_leave as cl
import cc_youtube as yt
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)
APP = "123-abc.apps.googleusercontent.com"
EVEN = [1 - i * 0.006 for i in range(100)]


def up(i, ago, kind="Video", sec=600):
    return {"id": i, "title": i, "type": kind, "ticker": "SOFI", "date": (TODAY - dt.timedelta(days=ago)).isoformat(), "sec": sec, "views": 1000}


class Google:
    """Answers like Google does. curves: what each video gets, tokens: what a sign-in gives."""

    def __init__(self, curves=None):
        self.curves, self.asked, self.no, self.scope = curves or {}, [], None, " ".join(yt.SCOPES)

    def __call__(self, url, form=None, token=""):
        self.asked.append((url, form, token))
        if self.no:
            raise self.no
        if url == yt.TOKEN:
            return {"access_token": "short", "expires_in": 3600, "scope": self.scope, **({"refresh_token": "long"} if form["grant_type"] == "authorization_code" else {})}
        if url == yt.REVOKE:
            return {}
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        curve = self.curves.get(q["filters"].split("==")[1], EVEN)
        rows = [[round((i + 1) / 100, 2), n, 0.6] for i, n in enumerate(curve)][::-1]
        return {"columnHeaders": [{"name": n} for n in ("elapsedVideoTimeRatio", "audienceWatchRatio", "relativeRetentionPerformance")], **({"rows": rows} if rows else {})}


class Leave(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cl._tables()
        with cl.with_db() as conn:
            conn.execute("DELETE FROM channel_curves")
            conn.commit()
        cl.numbers._state("curves_read", "")
        cl._now.update(done=0, of=0, error="", kind="")
        yt._path().unlink(missing_ok=True)
        yt._token.clear()
        yt._login.clear()
        self.google = Google()

    def connect(self):
        yt._save({"client_id": APP, "client_secret": "s", "refresh": "long"})

    def read(self, vs, today=TODAY):
        return cl.read(vs, today, self.google, lambda s: None)

    # ---------- signing in ----------

    def sign_in(self, answer):
        """Goes to Google and comes back with an answer, like his browser does."""
        done = []
        url = yt.begin(APP, "s", self.google, lambda: done.append(1))
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        with urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode(answer(q)), timeout=5) as r:
            words = r.read().decode()
        for _ in range(60):
            if not yt.status()["waiting"]:
                break
            time.sleep(0.05)
        time.sleep(0.05)
        return q, words, done

    def test_signing_in(self):
        q, words, done = self.sign_in(lambda q: {"state": q["state"], "code": "c"})
        self.assertEqual((q["code_challenge_method"], q["access_type"], q["redirect_uri"].startswith("http://127.0.0.1:")), ("S256", "offline", True))
        self.assertTrue(all(s.endswith(".readonly") for s in q["scope"].split()), "it can only read")
        self.assertIn("connected", words)
        self.assertEqual((yt.status(), done), ({"connected": True, "app": True, "waiting": False, "error": ""}, [1]))
        self.assertEqual(stat.S_IMODE(yt._path().stat().st_mode), 0o600)
        self.assertNotIn("long", json.dumps(yt.status()))

    def test_a_cancelled_sign_in_says_so(self):
        _, words, done = self.sign_in(lambda q: {"state": q["state"], "error": "access_denied"})
        self.assertIn("cancelled", words)
        self.assertEqual((yt.connected(), yt.status()["error"], done), (False, "The sign-in was cancelled.", []))

    def test_an_answer_nobody_asked_for_is_ignored(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.sign_in(lambda q: {"state": "other", "code": "c"})
        self.assertEqual((yt.connected(), self.google.asked), (False, []))
        yt.stop()

    def test_the_box_that_was_not_ticked(self):
        self.google.scope = yt.SCOPES[1]
        _, words, _ = self.sign_in(lambda q: {"state": q["state"], "code": "c"})
        self.assertIn("tick every box", words)
        self.assertFalse(yt.connected())
        self.google.scope = yt.READ  # the list of his uploads is needed too
        self.assertIn("tick every box", self.sign_in(lambda q: {"state": q["state"], "code": "c"})[1])
        self.assertFalse(yt.connected())

    def test_a_connection_that_says_nothing_does_not_hold_up_the_sign_in(self):
        def answer(q):
            self.idle = socket.create_connection(("127.0.0.1", urllib.parse.urlparse(q["redirect_uri"]).port))
            time.sleep(0.2)
            return {"state": q["state"], "code": "c"}
        self.assertIn("connected", self.sign_in(answer)[1])
        self.idle.close()
        self.assertEqual((yt.connected(), yt.status()["waiting"]), (True, False))

    def test_a_wrong_client_id(self):
        with self.assertRaises(ValueError):
            yt.begin("hello", "s", self.google)

    def test_signing_out_forgets_the_sign_in(self):
        self.connect()
        yt.leave(self.google)
        self.assertEqual((yt._saved(), self.google.asked[0][:2]), ({"client_id": APP, "client_secret": "s"}, (yt.REVOKE, {"token": "long"})))

    def test_what_google_refuses(self):
        kinds = lambda code, body: yt._why(code, json.dumps(body)).kind
        self.assertEqual([kinds(400, {"error": "invalid_grant"}), kinds(401, {"error": {"code": 401}}), kinds(401, {"error": "invalid_client"}), kinds(403, {"error": {"errors": [{"reason": "accessNotConfigured"}]}}),
                          kinds(403, {"error": {"message": "Forbidden"}}), kinds(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}), kinds(500, {})], ["login", "pass", "app", "off", "channel", "later", "later"])
        self.assertEqual(yt._why(502, "<html>").kind, "later")

    # ---------- reading ----------

    def test_what_is_due(self):
        vs = [up("s", 10, "Short"), up("v", 10), up("new", 1), up("old", 200), up("v2", 5), {**up("none", 9), "views": 0}]
        self.assertEqual([v["id"] for v in cl.due(vs, TODAY)], ["v2", "v", "s"])
        self.connect()
        self.google.curves = {"v2": []}
        self.assertEqual(self.read(vs), 3)
        self.assertEqual(cl.due(vs, TODAY), [])
        self.assertEqual([v["id"] for v in cl.due(vs, TODAY + dt.timedelta(days=1))], ["v2"], "no curve yet: again tomorrow")
        later = TODAY + dt.timedelta(days=20)
        self.assertIn("v", [v["id"] for v in cl.due(vs, later)])
        self.google.curves = {}
        self.read(vs, later)
        self.assertNotIn("v", [v["id"] for v in cl.due(vs, later + dt.timedelta(days=30))], "it was settled")

    def test_the_question_to_youtube(self):
        self.connect()
        self.read([up("v", 10)])
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.google.asked[-1][0]).query))
        self.assertEqual((q["ids"], q["filters"], q["dimensions"], q["startDate"], q["endDate"], self.google.asked[-1][2]), ("channel==MINE", "video==v", "elapsedVideoTimeRatio", "2026-12-14", "2026-12-25", "short"))
        self.assertEqual(cl.page([up("v", 10)], TODAY, "Video")["uploads"][0]["curve"], EVEN, "in the right order")

    def test_half_a_curve_is_no_curve(self):
        self.connect()
        self.google.curves = {"v": EVEN[:40]}
        self.read([up("v", 10)])
        self.assertEqual(cl.page([up("v", 10)], TODAY, "Video")["uploads"], [])

    def test_an_ended_sign_in_keeps_the_curves(self):
        self.connect()
        self.read([up("v", 10)])
        self.google.no = yt.Refused("login", "Please sign in again.")
        self.assertEqual(self.read([up("v", 10), up("w", 9)]), 0)
        p = cl.page([up("v", 10)], TODAY, "Video")
        self.assertEqual((len(p["uploads"]), p["login"]["connected"], p["login"]["app"], p["work"]["error"], p["work"]["of"]), (1, True, True, yt.ended(), 0))
        yt._save({**yt._saved(), "refused": 1})  # and it still says so much later
        self.read([up("v", 10), up("w", 9)])
        self.assertEqual((yt.connected(), cl._now["error"]), (False, yt.ENDED))

    def test_the_wrong_channel(self):
        self.connect()
        vs = [up(f"v{i}", 10 + i) for i in range(8)]
        self.google.curves = {v["id"]: [] for v in vs}
        self.read(vs)
        self.assertEqual((cl._now["kind"], cl._now["done"]), ("channel", 5))
        self.assertEqual(len(cl.due(vs, TODAY)), 8, "nothing is kept from it")

    # ---------- comparing ----------

    def test_a_drop_and_something_watched_again(self):
        self.connect()
        curve = list(EVEN)
        curve[40:] = [n - 0.15 for n in curve[40:]]       # 15 points gone in the 41st part
        curve[70] = curve[71] = curve[72] = 0.6           # and a part people went back to
        vs = [up(f"v{i}", 10 + i) for i in range(6)] + [up("odd", 9)]
        self.google.curves = {"odd": curve}
        self.read(vs)
        p = cl.page(vs, TODAY, "Video")
        odd = p["uploads"][0]
        self.assertEqual((odd["id"], [d["sec"] for d in odd["drops"]], [414 <= a["sec"] <= 432 for a in odd["again"]]), ("odd", [240], [True]))
        self.assertAlmostEqual(odd["start"], EVEN[5])
        self.assertAlmostEqual(odd["half_usual"], EVEN[50])
        self.assertEqual([(u["drops"], u["again"]) for u in p["uploads"][1:]], [([], [])] * 6, "nothing is made of an ordinary one")
        self.assertEqual((p["beside"], p["missing"]), (0.6, 0))

    def test_too_few_to_know_what_is_usual(self):
        self.connect()
        vs = [up(f"v{i}", 10 + i) for i in range(5)] + [up("new", 1)]
        self.read(vs)
        p = cl.page(vs, TODAY, "Video")
        self.assertEqual((p["usual"], p["uploads"][0]["usual"], p["uploads"][0]["drops"], p["missing"], p["young"]), (None, None, [], 1, 1))

    def test_a_short_shorter_than_its_opening(self):
        self.assertIsNone(cl.at(EVEN, 5, 4))
        self.assertEqual(cl.moments(EVEN, EVEN, 0, 5), ([], []))

    def test_the_routes(self):
        web = cc.app.test_client()
        with mock.patch.object(cc.numbers, "videos", return_value=[up("v", 10)]), mock.patch.object(cc.subprocess, "Popen") as opened:
            self.assertEqual(web.get("/api/channel/leave?kind=Podcast").status_code, 400)
            self.assertFalse(web.get("/api/channel/leave").get_json()["login"]["connected"])
            self.assertEqual(web.post("/api/channel/leave", json={}).status_code, 409)
            self.assertEqual(web.post("/api/youtube/login", json={"client_id": "x"}).status_code, 400)
            opened.assert_not_called()
            d = web.post("/api/youtube/login", json={"client_id": APP, "client_secret": "hush"}).get_json()
            self.assertTrue(d["waiting"] and opened.call_args[0][0][1].startswith(yt.AUTH))
            self.assertNotIn("hush", json.dumps(d))
            yt.stop()
            d = web.delete("/api/youtube/login").get_json()
            self.assertEqual((d["connected"], d["app"]), (False, True))


if __name__ == "__main__":
    unittest.main()
