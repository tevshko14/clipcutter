"""The numbers straight from YouTube, next to a made-up YouTube that knows the right answer for every video and day."""

import datetime as dt
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import cc_auto as au
import cc_numbers as nb
import cc_youtube as yt
import clipcutter as cc

D = dt.timedelta(days=1)
EXPORTED = dt.date(2026, 12, 25)
PART = 0.4  # how much of that day had passed when he made the export


class Tube:
    """videos: id -> (published, length, views on its first day). Each day brings 0.8 of the day before, and always one more."""

    def __init__(self, videos, today=EXPORTED + 4 * D, percent=True):
        self.videos, self.today, self.percent = videos, today, percent
        self.lag, self.reach_from, self.scale, self.asked, self.hidden, self.no, self.job, self.gone = 2, EXPORTED - 30 * D, {}, [], set(), None, None, set()
        self.behind, self.odd = 0, ""  # days the export's impressions end sooner than its views, and a line YouTube adds to every report

    def day(self, i, d):
        born, _, top = self.videos[i]
        n = (d - born).days
        views = 0 if n < 0 else int(top * 0.8 ** n) + 1
        return {"views": views, "engagedViews": views // 2, "estimatedMinutesWatched": views * 3, "subscribersGained": views // 50, "subscribersLost": 0, "estimatedRevenue": views * 0.004, "imp": views * 12, "clicks": views * 0.6}

    def total(self, i, end, part=1.0):
        out, d = dict.fromkeys(self.day(i, end), 0), self.videos[i][0]
        while d <= end:
            for k, n in self.day(i, d).items():
                out[k] += n * part if d == end and part != 1 else n
            d += D
        return out

    def export(self, end=EXPORTED, part=PART, since=""):
        rows = []
        for i, (born, sec, _) in self.videos.items():
            if born <= end and born.isoformat() >= since and i not in self.hidden:
                t = self.total(i, end, part)
                t.update({k: n for k, n in self.total(i, end - self.behind * D, part).items() if k in ("imp", "clicks")})
                rows.append(f'{i},"Micron story {i}","{born:%b} {born.day}, {born.year}",{sec},{int(t["views"])},{t["estimatedMinutesWatched"] / 60:.4f},{int(t["subscribersGained"])},{t["estimatedRevenue"]:.3f},{int(t["imp"])},{100 * t["clicks"] / (t["imp"] or 1):.2f}\n')
        return ("Content,Video title,Video publish time,Duration,Views,Watch time (hours),Subscribers,Estimated revenue (USD),Thumbnail impressions,Thumbnail click-through rate (%)\n" + "".join(rows)).encode()

    def __call__(self, url, form=None, token="", body=None, text=False):
        self.asked.append(url)
        if self.no:
            raise self.no
        if url == yt.TOKEN:
            return {"access_token": "short", "expires_in": 3600}
        at, q = url.split("?")[0], dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        done = self.today - self.lag * D
        if at == yt.REPORTS:
            names = [q["dimensions"], *q["metrics"].split(",")]
            end = min(dt.date.fromisoformat(q["endDate"]), done)
            if q["dimensions"] == "day":
                days = [dt.date.fromisoformat(q["startDate"]) + n * D for n in range(60)]
                rows = [[d.isoformat(), *[1] * (len(names) - 1)] for d in days if d <= end]
            else:
                rows = []
                for i in q["filters"].split("==")[1].split(","):
                    t = self.total(i, end) if i in self.videos and self.videos[i][0] <= end else None
                    if t:
                        rows.append([i, *(t[m] * self.scale.get(m, 1) for m in names[1:])])
            return {"columnHeaders": [{"name": n} for n in names], "rows": rows}
        if at == yt.DATA + "channels":
            return {"items": [{"id": "UCmine", "contentDetails": {"relatedPlaylists": {"uploads": "UUmine"}}}]}
        if at == yt.DATA + "playlistItems":
            ids, n = list(self.videos), int(q.get("pageToken") or 0)
            return {"items": [{"contentDetails": {"videoId": i}} for i in ids[n:n + 50]], **({"nextPageToken": str(n + 50)} if n + 50 < len(ids) else {})}
        if at == yt.DATA + "videos":
            return {"items": [{"id": i, "snippet": {"title": f"Micron story {i}", "publishedAt": f"{self.videos[i][0]}T20:00:00Z"}, "contentDetails": {"duration": f"PT{self.videos[i][1] // 60}M{self.videos[i][1] % 60}S"},
                               "status": {"privacyStatus": "private" if i in self.hidden else "public"}, "statistics": {"viewCount": str(self.total(i, self.today)["views"])}} for i in q["id"].split(",") if i in self.videos]}
        if at == yt.BULK + "v1/jobs":
            if body:
                self.job = {"id": "j1", **body}
                return self.job
            return {"jobs": [self.job]} if self.job else {}
        if at == yt.BULK + "v1/jobs/j1/reports":
            days = [self.reach_from + n * D for n in range((done - self.reach_from).days + 1)]
            return {"reports": [{"id": f"r{d}", "startTime": f"{d}T08:00:00Z", "createTime": f"{d + 2 * D}T01:00:00Z", "downloadUrl": f"{yt.BULK}v1/media/{d}"} for d in days if d not in self.gone]}
        if at.startswith(yt.BULK + "v1/media/"):
            d = dt.date.fromisoformat(at.rsplit("/", 1)[1])
            rows = [(i, self.day(i, d)) for i in self.videos if self.videos[i][0] <= d]
            return "date,channel_id,video_id,video_thumbnail_impressions,video_thumbnail_impressions_ctr\n" + "".join(f"{d:%Y%m%d},UCmine,{i},{t['imp']},{t['clicks'] / t['imp'] * (100 if self.percent else 1)}\n" for i, t in rows) + f"{d:%Y%m%d},UCmine,,5,0\n" + self.odd
        raise AssertionError(url)


class Auto(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        nb._tables()
        au._tables()
        yt._token.clear()
        with nb.with_db() as conn:
            for t in ("channel_state", "channel_saves", "channel_labels", "channel_reach", "channel_reach_days"):
                conn.execute(f"DELETE FROM {t}")
            conn.commit()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (mock.patch.object(nb.prod, "get_neon_dir", return_value=Path(tmp.name)), mock.patch.object(nb, "APP_DIR", Path(tmp.name)), mock.patch.object(yt, "APP_DIR", Path(tmp.name)), mock.patch.object(nb, "cards", lambda: [])):
            p.start()
            self.addCleanup(p.stop)
        self.videos = {f"v{n:02d}": (EXPORTED - (1 + 2 * n) * D, 600, 1000 + 37 * n) for n in range(40)}
        self.tube = Tube(self.videos)
        nb._write(list(nb.COLUMNS), [nb._row({**v, "views": 100, "ticker": "MU", "type": "Video"}) for v in nb.read_export(self.tube.export())])
        nb.begin(self.tube.export(), "export.csv")
        nb.save()
        self.made_on(EXPORTED)
        yt._save({"client_id": "a", "client_secret": "b", "refresh": "long", "money": True})
        nb._state("channel_id", "UCmine")
        self.members = []  # what YouTube's members-only list has, and never the real one
        real = nb.look_for_members
        look = mock.patch.object(nb, "look_for_members", lambda: real(lambda url: self.page(self.members)))
        look.start()
        self.addCleanup(look.stop)

    def page(self, ids, said=None):
        return f'"numVideosText":{{"runs":[{{"text":"{said or len(ids)}"}},{{"text":" videos"}}]}}' + "".join(f'"contentId":"{i}","videoId":"other-video"' for i in ids)

    def made_on(self, day):
        """The last export was saved on the day it was made."""
        with nb.with_db() as conn:
            s, at = nb.last_save(), dt.datetime.combine(day, dt.time(10)).timestamp()
            conn.execute("UPDATE channel_saves SET at = ?, draft = ? WHERE id = ?", (at, json.dumps({**json.loads(s["draft"]), "at": at}), s["id"]))
            conn.commit()

    def run_(self, day=None, **more):
        if day:
            self.tube.today = day
        return au.run(self.tube.today, ask=self.tube, **more)

    def now(self):
        return {v["id"]: v for v in nb.videos()}

    def right(self, end, ids=None):
        now = self.now()
        for i in ids or self.videos:
            t, v = self.tube.total(i, end), now[i]
            self.assertEqual((v["views"], v["engaged"], v["subs"]), (t["views"], t["engagedViews"], t["subscribersGained"]), i)
            self.assertAlmostEqual(v["watch"], t["estimatedMinutesWatched"] / 60, delta=0.051)
            self.assertAlmostEqual(v["rev"], t["estimatedRevenue"], delta=0.0051)
            self.assertAlmostEqual(v["imp"], t["imp"], delta=max(8, 0.001 * t["imp"]), msg=i)
            self.assertAlmostEqual(v["ctr"], 100 * t["clicks"] / t["imp"], delta=0.02)

    def test_the_export_is_found_and_every_number_agrees(self):
        self.assertFalse(self.run_())
        p = au.page()
        self.assertEqual((p["step"], p["match"]["day"], p["match"]["ok"]), ("ready", EXPORTED.isoformat(), True))
        self.assertEqual({k: (m["right"], m["of"]) for k, m in p["match"]["of"].items()}, {"views": (40, 40), "watch": (40, 40), "subs": (40, 40), "rev": (40, 40), "imp": (15, 15), "ctr": (15, 15)})
        self.assertAlmostEqual(au.base()["share"], PART, delta=0.02)
        self.assertIsNone(nb.draft())  # nothing is touched before he says so

    def test_he_looks_first_and_then_they_stay_up_to_date_by_themselves(self):
        self.run_()
        before = self.now()
        self.assertTrue(self.run_(first=True))
        d = nb.draft()
        self.assertEqual((d["auto"], len(d["changed"]), d["held"], self.now(), nb.open_questions(d), au.page()["step"]), (True, 40, [], before, 1, "check"))
        nb.save()
        self.right(EXPORTED + 2 * D)
        self.assertEqual((au.on(), nb.draft(), nb.taken(nb.videos())), (True, None, EXPORTED + 2 * D))
        told = []
        self.assertTrue(self.run_(EXPORTED + 20 * D, changed=lambda: told.append(1)))
        self.right(EXPORTED + 18 * D)
        self.assertEqual((told, au.page()["step"], {v["ticker"] for v in nb.videos()}), ([1], "on", {"MU"}))
        self.assertFalse(self.run_())  # nothing new yet

    def test_a_new_video_waits_for_him_and_a_hidden_one_is_left_out(self):
        self.run_()
        self.run_(first=True)
        nb.save()
        self.videos["new"] = (EXPORTED + 3 * D, 600, 5000)
        self.videos["secret"] = (EXPORTED + 3 * D, 600, 5000)
        self.tube.hidden.add("secret")
        self.run_(EXPORTED + 9 * D)
        d = nb.draft()
        self.assertEqual(([n["id"] for n in d["new"]], nb.open_questions(d), "new" in self.now()), (["new"], 1, False))
        nb.answer([{"id": "new", "type": "Video", "ticker": "MU"}])
        self.run_(EXPORTED + 12 * D)  # his answer survives the next day's numbers
        self.assertTrue(nb.draft()["new"][0]["ok"])
        nb.save()
        self.right(EXPORTED + 10 * D, ["new", "v00", "v39"])
        self.assertNotIn("secret", self.now())

    def test_videos_only_members_can_see_are_left_out_by_themselves(self):
        ids = [f"member{n:05d}" for n in range(3)]
        self.run_()
        for i in [*ids, "new"]:
            self.videos[i] = (EXPORTED + D, 600, 50)
        self.run_(first=True)
        nb.answer([{"id": ids[0], "type": "Video", "ticker": "MEMBERS ONLY"}])
        self.assertEqual(len(nb.draft()["new"]), 4)
        self.members = ids
        au.members()  # the list comes in later: they go, also one he had labeled
        d = nb.draft()
        self.assertEqual(([n["id"] for n in d["new"]], sorted(n["id"] for n in d["members"]), len(d["changed"])), (["new"], ids, 40))
        nb.leave_members_out(False)  # the switch brings them back, with his label
        self.assertEqual({n["id"]: n["ok"] for n in nb.draft()["new"]}, {"new": False, ids[0]: True, ids[1]: False, ids[2]: False})
        nb.leave_members_out(True)
        nb.answer([{"id": "new", "type": "Video", "ticker": "MU"}])
        nb.save()
        self.assertEqual((set(ids) & set(self.now()), "new" in self.now(), nb.draft()), (set(), True, None))
        self.run_(EXPORTED + 9 * D)
        self.assertEqual((nb.draft(), set(ids) & set(self.now())), (None, set()), "and they don't come back the next day")
        self.members = ids[1:]  # one was opened for everyone
        self.run_(EXPORTED + 12 * D)
        self.assertEqual([n["id"] for n in nb.draft()["new"]], ids[:1])

    def test_a_members_list_that_is_odd_changes_nothing(self):
        a, b, c = (f"member{n:05d}" for n in range(3))
        self.assertEqual((nb.look_for_members(), nb._members()), (0, set()))
        self.members = [a, b]
        au.members()
        for page in ("", "<html>Before you continue</html>", '"contentId":"' + c + '"'):
            with mock.patch.object(nb, "look_for_members", side_effect=OSError("offline")) if not page else mock.patch.object(self, "page", lambda ids, p=page: p):
                au.members()
            self.assertEqual(nb._members(), {a, b})
        with mock.patch.object(self, "page", lambda ids, real=self.page: real([c], 250)):
            au.members()
        self.assertEqual(nb._members(), {a, b, c}, "a long list only shows its newest, the older ones stay known")
        with nb.with_db() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS channel_uploads (video TEXT PRIMARY KEY, kind TEXT, title TEXT, published REAL)")
            conn.execute("INSERT OR REPLACE INTO channel_uploads VALUES (?,?,?,?)", (a, "Video", "x", 1))
            conn.commit()
        self.addCleanup(self.forget, a)
        self.members = [a, b]
        au.members()
        self.assertEqual(nb._members(), {b}, "what everyone can see is never left out")

    def forget(self, vid):
        with nb.with_db() as conn:
            conn.execute("DELETE FROM channel_uploads WHERE video = ?", (vid,))
            conn.commit()

    def test_numbers_that_differ_are_shown_and_never_used(self):
        self.tube.scale = {"estimatedRevenue": 1.2}
        self.run_()
        p = au.page()
        self.assertEqual((p["step"], p["match"]["of"]["rev"]["ok"], p["match"]["of"]["views"]["ok"], len(p["match"]["of"]["rev"]["off"])), ("differs", False, True, 5))
        self.assertFalse(self.run_(first=True))
        self.assertIsNone(nb.draft())

    def test_it_waits_until_youtube_is_as_far_as_the_export(self):
        self.run_(EXPORTED + D)
        self.assertEqual((au.page()["step"], au.page()["match"]), ("wait", None))
        self.tube.reach_from = EXPORTED + D
        self.run_(EXPORTED + 3 * D)
        self.assertEqual(au.page()["step"], "reach")

    def test_a_missing_day_of_impressions_stops_the_update_instead_of_counting_too_few(self):
        self.run_()
        self.run_(first=True)
        nb.save()
        self.tube.gone.add(EXPORTED + 5 * D)
        self.run_(EXPORTED + 12 * D)
        self.assertEqual((nb._state("auto_through"), au.page()["gap"]), ((EXPORTED + 4 * D).isoformat(), True))
        self.right(EXPORTED + 4 * D)
        self.tube.gone.clear()
        self.run_()
        self.right(EXPORTED + 10 * D)

    def test_a_click_rate_sent_as_a_share_reads_the_same(self):
        self.tube.percent = False
        self.run_()
        self.assertTrue(au.page()["match"]["ok"])

    def test_one_odd_row_does_not_change_how_click_rates_are_read(self):
        """More clicks than impressions, as YouTube really sent it: 2.0 among thousands of shares."""
        self.tube.percent, self.tube.odd = False, "20261210,UCmine,old,1,2.0\n"
        self.run_()
        self.assertTrue(au.page()["match"]["ok"])
        self.run_(first=True)
        nb.save()
        self.right(EXPORTED + 2 * D)

    def test_impressions_that_end_a_day_before_the_views(self):
        self.tube.behind = 1
        nb._write(list(nb.COLUMNS), [nb._row({**v, "views": 100, "ticker": "MU", "type": "Video"}) for v in nb.read_export(self.tube.export())])
        nb.begin(self.tube.export(), "export.csv")
        nb.save()
        self.made_on(EXPORTED)
        self.run_()
        p = au.page()["match"]
        self.assertEqual((p["day"], au.base()["imp_day"], p["of"]["imp"], p["of"]["ctr"]["ok"], p["ok"]), (EXPORTED.isoformat(), (EXPORTED - D).isoformat(), {"right": 15, "of": 15, "off": [], "ok": True}, True, True))
        self.assertAlmostEqual(au.base()["imp_share"], PART, delta=0.02)
        self.run_(first=True)
        nb.save()
        self.right(EXPORTED + 2 * D)  # also the older ones, where the export is continued: no day is lost or counted twice

    def test_an_export_that_waits_goes_first_and_a_new_one_is_compared_again(self):
        self.run_()
        nb.begin(self.tube.export(EXPORTED + 3 * D), "again.csv")
        with self.assertRaisesRegex(ValueError, "still waits"):
            self.run_(first=True)
        nb.save()
        self.made_on(EXPORTED + 3 * D)
        self.assertEqual((au.page()["step"], au.page()["match"]), ("wait", None))
        self.run_(EXPORTED + 6 * D)
        self.assertEqual((au.page()["step"], au.page()["match"]["day"]), ("ready", (EXPORTED + 3 * D).isoformat()))

    def test_a_ninety_day_export_leaves_the_impressions_of_older_videos_alone(self):
        with nb.with_db() as conn:
            conn.execute("UPDATE channel_saves SET starts = ?", ((EXPORTED - 50 * D).isoformat(),))
            conn.commit()
        old = self.now()["v39"]
        self.run_()
        self.run_(first=True)
        nb.save()
        now = self.now()["v39"]
        self.assertEqual((now["imp"], now["ctr"], now["views"]), (old["imp"], old["ctr"], self.tube.total("v39", EXPORTED + 2 * D)["views"]))
        self.right(EXPORTED + 2 * D, ["v00", "v10", "v20"])

    def test_a_small_correction_passes_and_a_big_one_waits_once(self):
        self.run_()
        self.run_(first=True)
        nb.save()
        self.tube.scale = {"views": 0.995}
        self.run_(EXPORTED + 6 * D)
        self.assertIsNone(nb.draft())
        self.tube.scale = {"views": 0.6}
        self.run_(EXPORTED + 7 * D)
        d = nb.draft()
        self.assertGreater(len(d["held"]), 30)
        nb.answer([{"id": h["id"], "use": False} for h in d["held"]])
        self.run_(EXPORTED + 8 * D)
        self.assertTrue(all(h["use"] is False for h in nb.draft()["held"]))
        nb.save()
        self.run_(EXPORTED + 9 * D)
        self.assertIsNone(nb.draft())

    def test_undo_goes_back_to_before_and_asks_again(self):
        self.run_()
        before = self.now()
        self.run_(first=True)
        nb.save()
        self.run_(EXPORTED + 9 * D)
        nb.undo()
        self.assertEqual((self.now(), au.on(), nb.draft()["auto"], au.page()["step"]), (before, False, True, "check"))

    def test_back_to_exports_stays_that_way(self):
        self.run_()
        self.run_(first=True)
        nb.save()
        self.videos["new"] = (EXPORTED + 3 * D, 600, 5000)
        self.run_(EXPORTED + 9 * D)
        before = self.now()
        cc.app.test_client().delete("/api/channel/auto")
        self.assertFalse(self.run_(EXPORTED + 14 * D))
        self.assertEqual((au.on(), nb.draft(), self.now(), au.page()["step"]), (False, None, before, "ready"))

    def test_another_channel_or_an_ended_sign_in_changes_nothing(self):
        self.run_()
        nb._state("channel_id", "UCother")
        with self.assertRaisesRegex(ValueError, "another channel"):
            self.run_(first=True)
        self.tube.no = yt.Refused("login", "Google ended the sign-in. Please sign in again.")
        yt._token.clear()
        self.assertFalse(self.run_())
        self.assertEqual((yt.connected(), au.page()["work"]["kind"], yt.pause(au.EVERY)), (True, "login", 3600))
        yt._save({**yt._saved(), "refused": yt.time.time() - 3600})
        self.assertFalse(self.run_())  # an hour later it says so again
        self.assertEqual((yt.connected(), au.page()["work"]["kind"], nb.draft(), yt.pause(au.EVERY)), (False, "login", None, au.EVERY))

    def test_one_refusal_does_not_sign_him_out(self):
        self.tube.no = yt.Refused("login", yt.ENDED)
        self.run_()
        self.run_()  # right after it: still not believed
        self.assertTrue(yt.connected())
        self.tube.no = None
        self.run_()
        self.assertEqual((yt.connected(), "refused" in yt._saved(), au.page()["work"]["error"], au.page()["step"]), (True, False, "", "ready"))

    def test_a_pass_that_is_not_taken_is_renewed(self):
        real, left = self.tube, [1]

        def ask(url, form=None, **more):
            if url != yt.TOKEN and left[0]:
                left[0] -= 1
                raise yt._why(401, '{"error": {"code": 401, "status": "UNAUTHENTICATED"}}')
            return real(url, form, **more)
        self.assertTrue(yt.data(ask, "channels")["items"])
        self.assertEqual(sum(u == yt.TOKEN for u in real.asked), 2)
        left[0] = 99
        with self.assertRaises(yt.Refused) as no:
            yt.data(ask, "channels")
        self.assertEqual((no.exception.kind, yt.connected()), ("later", True))

    def test_the_reason_is_written_down(self):
        with self.assertLogs("clipcutter.youtube", "WARNING") as told:
            yt._why(400, '{"error": "invalid_grant", "error_description": "Token has been expired or revoked."}')
        self.assertIn("Token has been expired or revoked", told.output[0])

    def test_the_sign_in_only_goes_to_youtube(self):
        with self.assertRaises(yt.Refused):
            yt.fetch(self.tube, "https://example.com/v1/media/x")
        self.assertFalse(any("example" in u for u in self.tube.asked))

    def test_lengths_are_read(self):
        self.assertEqual([au._seconds(s) for s in ("PT59S", "PT2H3M4S", "PT10M", "P1DT1S", "P0D", "")], [59, 7384, 600, 86401, 0, 0])

    def test_the_page_gets_plain_answers(self):
        c = cc.app.test_client()
        self.assertEqual(c.get("/api/channel/auto").get_json()["auto"]["step"], "wait")
        yt.forget()
        self.assertEqual(c.post("/api/channel/auto", json={"use": True}).status_code, 409)
        self.assertNotIn("long", c.get("/api/channel/auto").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
