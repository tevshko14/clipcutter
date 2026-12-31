"""What to make more and less of, with made-up uploads."""

import datetime as dt
import unittest
from unittest import mock

import cc_advice as ad
import clipcutter as cc

TODAY = dt.date(2026, 12, 25)


def up(ticker, watch, ago, kind="Video", sec=600, **more):
    return {"id": f"{ticker}{kind}{ago}", "title": f"{ticker} {ago}", "ticker": ticker, "type": kind, "date": (TODAY - dt.timedelta(days=ago)).isoformat(),
            "watch": watch, "views": 1000, "rev": watch / 10 if watch else None, "sec": sec, **more}


def channel(kind="Video", good=5, poor=5):
    """Ten usual uploads, and a good and a poor label between them."""
    return [up("OKAY", 100 + d % 3, d, kind) for d in range(10, 60, 5)] + [up("GOOD", 300, 11 + 6 * i, kind) for i in range(good)] + [up("POOR", 30, 12 + 6 * i, kind) for i in range(poor)]


class Advice(unittest.TestCase):
    def setUp(self):
        cc.app.config["TESTING"] = True
        cc.init_db()
        cc.early._tables()
        with cc.early.with_db() as conn:  # no new uploads next to the made-up ones
            conn.execute("DELETE FROM channel_uploads")
            conn.commit()

    def say(self, vs, kind="Video", **more):
        return {k: r["say"] for k, r in ad.labels(vs, kind, TODAY, TODAY, **more).items()}

    def test_five_uploads_on_one_side_make_advice(self):
        self.assertEqual(self.say(channel()), {"GOOD": "more", "OKAY": "usual", "POOR": "less"})

    def test_fewer_only_lean_and_one_or_two_say_nothing(self):
        r = ad.labels(channel(good=4, poor=2), "Video", TODAY, TODAY)
        self.assertEqual([(r[k]["say"], r[k]["lean"]) for k in ("GOOD", "POOR")], [("early", "more"), ("early", "")])

    def test_one_hit_does_not_carry_a_label(self):
        vs = channel(good=0) + [up("LUCKY", 5000, 13), *(up("LUCKY", 90, d) for d in (19, 25, 31, 37))]
        self.assertEqual(self.say(vs)["LUCKY"], "usual")

    def test_most_of_them_have_to_agree(self):
        self.assertEqual(ad.judge("Video", [2, 2, 2, 0.5, 0.5])[0], "usual")
        self.assertEqual(ad.judge("Video", [2, 2, 2, 0.5])[0], "more")
        self.assertEqual(ad.judge("Video", [0.5, 0.5, 0.5, 2])[0], "less")
        self.assertEqual((ad.judge("Video", [1.15] * 5)[0], ad.judge("Livestream", [1.15] * 5)[0]), ("usual", "more"))

    def test_a_slow_month_is_not_held_against_a_stock(self):
        early = [up("OLD", 400, d) for d in range(91, 118, 3)]
        late = [up("NOW", 100, d) for d in range(10, 40, 3)]
        self.assertEqual({k: r["ratio"] for k, r in ad.labels(early + late, "Video", TODAY, TODAY).items()}, {"OLD": 1, "NOW": 1})

    def test_what_does_not_count(self):
        shift = (TODAY - ad.VIEW_SHIFT_DATE.date()).days
        more = [up("GOOD", 1, 3), up("GOOD", 1, shift + 1), up("GOOD", None, 20), up("GOOD", 1, 21, "Short"), up("GOOD", 1, -2)]
        self.assertEqual(ad.labels(channel() + more, "Video", TODAY, TODAY)["GOOD"]["n"], 5)
        self.assertEqual(ad.labels(channel() + [up("GOOD", 1, shift)], "Video", TODAY, TODAY)["GOOD"]["n"], 6)
        self.assertEqual(ad.labels(channel(), "Video", TODAY, TODAY - dt.timedelta(days=10))["GOOD"]["n"], 4, "older numbers settle later")
        self.assertEqual(ad.labels(channel()[:8], "Video", TODAY, TODAY), {}, "too few to know what is usual")

    def test_the_replay_only_knows_what_came_before(self):
        vs = [up("OKAY", 100, d) for d in range(10, 200, 5)] + [up("GOOD", 300, d) for d in range(12, 200, 15)]
        r = ad.record(vs, "Video", TODAY, TODAY)
        self.assertEqual((r["more"]["above"], r["more"]["labels"], r["less"]["n"]), (r["more"]["n"], ["GOOD"], 0))
        self.assertGreater(r["more"]["n"], 3)
        turned = [v if v["ticker"] == "OKAY" or v["date"] < (TODAY - dt.timedelta(days=60)).isoformat() else {**v, "watch": 10} for v in vs]
        r = ad.record(turned, "Video", TODAY, TODAY)["more"]
        self.assertLess(r["above"], r["n"], "a stock that turns bad shows up as wrong advice")

    def test_covering_it_again_needs_enough_to_say_anything(self):
        self.assertIsNone(ad.again(channel(), "Video", TODAY, TODAY))
        a = ad.again([up("BUSY", 100, d) for d in range(10, 130, 3)] + [up("RARE", 100, d) for d in range(11, 330, 20)], "Video", TODAY, TODAY)
        self.assertEqual((a["ratio"], a["first"]), (1, 1))

    def test_the_page(self):
        vs = channel() + channel("Livestream") + [up("GOOD", 9, 1), up("GOOD", 9, 2, "Short")]
        with mock.patch.object(cc.numbers, "videos", return_value=vs), mock.patch.object(cc.numbers, "taken", return_value=TODAY), \
                mock.patch.object(cc.news, "now_et", return_value=dt.datetime(2026, 12, 25, 9, tzinfo=cc.news.ET)):
            d = cc.app.test_client().get("/api/channel/advice").get_json()
        self.assertEqual((d["ok"], d["since"], list(d["kinds"])), (True, "2026-08-27", ["Livestream", "Video"]))
        k = d["kinds"]["Video"]
        self.assertEqual(([r["label"] for r in k["rows"]], k["n"]), (["GOOD", "OKAY", "POOR"], 20))
        good = k["rows"][0]
        self.assertEqual((good["n"], good["above"], good["watch"], good["rev"], good["per_hour"], good["last"], len(good["dots"])), (5, 5, 300, 30, 1800, "2026-12-24", 5))
        self.assertAlmostEqual(sum(r["uploads"] for r in k["rows"]), 1)
        self.assertAlmostEqual(sum(r["hours"] for r in k["rows"]), 1)

    def test_uploads_too_new_to_count_are_named(self):
        vs = channel("Livestream") + [up("GOOD", 9, 7, "Livestream")] + [up("BELL", 9, d, "Livestream") for d in (0, 1, 3, 6)] + [up("BELL", 40, 7 + i, "Livestream") for i in range(1)] + [up("DEBUT", 9, 2, "Livestream")]
        k = ad.page(vs, TODAY, TODAY)["kinds"]["Livestream"]
        rows = {r["label"]: r for r in k["rows"]}
        self.assertEqual({n: (r["n"], r["new"]) for n, r in rows.items()}, {"GOOD": (6, 0), "OKAY": (10, 0), "POOR": (5, 0), "BELL": (3, 2), "DEBUT": (1, 0)})
        self.assertEqual((k["n"], k["new"], k["days"], rows["BELL"]["last"], rows["DEBUT"]["say"]), (25, 2, 2, TODAY.isoformat(), "early"))
        self.assertEqual([(d["date"][-2:], d.get("new", False)) for d in rows["BELL"]["dots"]][-2:], [((TODAY - dt.timedelta(days=n)).isoformat()[-2:], True) for n in (0, 1)])
        self.assertEqual(sum(len(r["dots"]) for r in k["rows"]), k["n"] + k["new"])  # none is missing

    def test_a_video_still_waits_a_week(self):
        k = ad.page(channel() + [up("BELL", 9, d) for d in (0, 3, 6)], TODAY, TODAY)["kinds"]["Video"]
        bell = next(r for r in k["rows"] if r["label"] == "BELL")
        self.assertEqual((k["days"], bell["n"], bell["new"], bell["dots"]), (7, 0, 3, []))

    def test_a_show_tag_comes_only_from_its_own_folder(self):
        web, folder = cc.app.test_client(), cc.mot.MOTION_ASSETS_DIR / "show_tags"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "MADE UP SHOW.png").write_bytes(b"picture")
        try:
            r = web.get("/api/show-tag/Made%20Up%20Show")
            self.assertEqual((r.status_code, r.data), (200, b"picture"))
            r.close()
            for name in ("Other", "..%2Fcustom_logos%2FSOFI", "a.b"):
                self.assertEqual(web.get("/api/show-tag/" + name).status_code, 404, name)
        finally:
            (folder / "MADE UP SHOW.png").unlink()

    def test_nothing_saved_yet(self):
        with mock.patch.object(cc.numbers, "videos", return_value=[]):
            d = cc.app.test_client().get("/api/channel/advice").get_json()
        self.assertEqual((d["ok"], d["kinds"]["Video"]["rows"], d["kinds"]["Video"]["n"]), (True, [], 0))


if __name__ == "__main__":
    unittest.main()
