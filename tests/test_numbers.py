"""The channel's numbers, with a made-up channel: what is saved by itself, what waits, and that nothing is lost."""

import datetime as dt
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import cc_numbers as nb
import clipcutter as cc

START = dt.date(2026, 1, 5)
EXPORT = "Content,Video title,Video publish time,Duration,Views,Watch time (hours),Subscribers,Estimated revenue (USD),Thumbnail impressions,Thumbnail click-through rate (%)\n"


def saved(i, title="", kind="Video", ticker="MU", views=1000, sec=600):
    """A video in the file he has: one every ten days."""
    return {"id": f"old{i}", "title": title or f"Micron story {i}", "date": (START + dt.timedelta(days=10 * i)).isoformat(), "sec": sec, "views": views, "watch": 50.0, "subs": 5.0, "rev": 4.5, "imp": 9000.0, "ctr": 6.0, "type": kind, "ticker": ticker}


def line(e, **more):
    e = {**e, **more}
    d = dt.date.fromisoformat(e["date"])
    show = lambda v: "" if v is None else str(v)
    return ",".join([e["id"], f'"{e["title"]}"', f'"{d:%b} {d.day}, {d.year}"', str(e["sec"]), *(show(e[k]) for k in ("views", "watch", "subs", "rev", "imp", "ctr"))]) + "\n"


def fresh(i, title, sec=600, date="2026-07-01", **more):
    return {**saved(0), "id": f"new{i}", "title": title, "sec": sec, "date": date, **more}


class Base(unittest.TestCase):
    def setUp(self):
        cc.init_db()
        nb._tables()
        with nb.with_db() as conn:
            for t in ("channel_state", "channel_saves", "channel_labels"):
                conn.execute(f"DELETE FROM {t}")
            conn.commit()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cards = []
        for p in (mock.patch.object(nb.prod, "get_neon_dir", return_value=Path(tmp.name)), mock.patch.object(nb, "APP_DIR", Path(tmp.name) / "app"), mock.patch.object(nb, "cards", lambda: self.cards)):
            p.start()
            self.addCleanup(p.stop)
        self.old = [saved(i) for i in range(12)]
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in self.old])

    def bring(self, *new, change=None, rows=None):
        """An export with every saved video a little higher, and the new ones."""
        change = change or {}
        text = EXPORT + "Total,,,,99999,,,,,\n" + "".join(line(e, **{"views": e["views"] + 10, **change.get(e["id"], {})}) for e in (self.old if rows is None else rows)) + "".join(line(e) for e in new) + "Showing top 500 results,,,,,,,,,\n"
        return nb.begin(text.encode(), "export.csv")

    def now(self):
        return {v["id"]: v for v in nb.videos()}


class Reading(Base):
    def test_the_total_and_the_note_are_not_videos(self):
        self.assertEqual(self.bring()["seen"], 12)

    def test_the_zip_from_youtube_works_as_it_is(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("Chart data.csv", "Date,Views\n2026-01-01,4\n")
            z.writestr("Table data.csv", EXPORT + line(saved(1)))
        self.assertEqual([r["id"] for r in nb.read_export(out.getvalue())], ["old1"])

    def test_a_file_that_is_not_the_export_says_so_and_changes_nothing(self):
        before = nb.path().read_bytes()
        for raw in (b"", b"Date,Views\n1,2\n", EXPORT.encode(), b"PK not really a zip", b"\x00\x01\x02"):
            with self.assertRaises(ValueError):
                nb.begin(raw, "x")
        self.assertEqual((nb.path().read_bytes(), nb.draft()), (before, None))

    def test_the_file_keeps_the_formats_of_his_sheet(self):
        row = nb._row(saved(0, views=5432, sec=1110))
        self.assertEqual([row[c] for c in ("Video publish date", "Duration (mins)", "Views", "Estimated revenue (USD)", "Impressions", "Impressions CTR (%)", "Month (Clean)", "Weekly Breakdown (as of Mon)")],
                         ["Jan 5, 2026", "18.5", "5,432", "$4.50", "9,000", "6.00%", "Jan, 26", "26-02"])
        self.assertEqual([nb.week(dt.date(2026, *d)) for d in ((1, 1), (1, 4), (1, 5), (11, 30))], ["26-01", "26-01", "26-02", "26-49"])

    def test_columns_of_his_own_survive_a_save(self):
        text = nb.path().read_text().replace("Content,", "Content,My note,", 1).replace("\nold", "\nold", 1)
        heads, rows = nb._sheet(text.splitlines()[0] + "\n" + "\n".join(r.replace(",", ",hello,", 1) for r in text.splitlines()[1:]) + "\n")
        nb._write(heads, rows)
        self.bring()
        nb.save()
        self.assertEqual({r["My note"] for r in nb._load()[1]}, {"hello"})


class Trust(Base):
    def test_a_ninety_day_export_leaves_older_videos_alone(self):
        cut = {e["id"]: {"views": 40, "watch": 1, "imp": 100} for e in self.old[:4]} | {"old3": {"views": None, "watch": None, "subs": None, "rev": None, "imp": None, "ctr": None}}
        d = self.bring(fresh(1, "Micron before the cut", date="2026-01-20"), change=cut)
        self.assertEqual((d["starts"], len(d["left"]), len(d["changed"]), d["held"], [m["id"] for m in d["missed"]]), (self.old[4]["date"], 4, 8, [], ["new1"]))
        nb.save()
        self.assertEqual((self.now()["old2"]["views"], self.now()["old3"]["views"], self.now()["old4"]["views"], "new1" in self.now()), (1000, 1000, 1010, False))

    def test_a_lifetime_export_counts_everything_even_if_one_video_fell(self):
        d = self.bring(change={"old5": {"views": 700}})
        self.assertEqual((d["starts"], [h["id"] for h in d["held"]], len(d["changed"])), ("", ["old5"], 11))

    def test_an_export_that_cannot_be_judged_is_refused(self):
        for more in ({"change": {e["id"]: {"views": 3} for e in self.old}}, {"change": {e["id"]: {"views": 3} for e in self.old[:9]}}, {"rows": self.old[:2]}):
            with self.assertRaisesRegex(ValueError, "Lifetime"):
                self.bring(**more)
        self.assertIsNone(nb.draft())

    def test_a_number_that_looks_wrong_waits_and_the_old_one_stays(self):
        d = self.bring(change={"old1": {"views": 990}, "old2": {"imp": 100000, "ctr": 90}, "old3": {"watch": 9000}, "old4": {"rev": 1}, "old5": {"rev": 4.4}})
        self.assertEqual({h["id"]: h["why"].split()[0] for h in d["held"]}, {"old1": "Fewer", "old2": "More", "old3": "Watched", "old4": "A"})
        nb.answer([{"id": "old1", "use": True}, {"id": "old2", "use": False}])
        self.assertEqual(nb.save(), {"added": 0, "updated": 9, "waiting": 2})
        self.assertEqual([self.now()[k]["views"] for k in ("old1", "old2", "old3")], [990, 1000, 1000])
        self.assertEqual([h["id"] for h in nb.draft()["held"]], ["old4", "old3"][::-1])

    def test_an_empty_cell_never_wipes_a_number(self):
        self.bring(change={"old1": {"rev": None, "subs": None}})
        nb.save()
        self.assertEqual((self.now()["old1"]["rev"], self.now()["old1"]["subs"], self.now()["old1"]["views"]), (4.5, 5, 1010))

    def test_the_public_count_catches_a_wrong_number_and_is_never_required(self):
        text = (EXPORT + "".join(line(e, views=1010) for e in self.old) + line(fresh(1, "Micron", views=400))).encode()
        d = nb.begin(text, "x", "https://example.com/c", look=lambda _: {"old1": 1012, "old11": 5000, "new1": 90})
        self.assertEqual((d["public"], [h["id"] for h in d["held"]], bool(d["new"][0]["why"])), (3, ["old11"], True))
        for look in (mock.Mock(side_effect=OSError("offline")), lambda _: {}):
            self.assertIsNone(nb.begin(text, "x", "https://example.com/c", look=look)["public"])

    def test_the_public_feed_is_read(self):
        channel = "UC" + "a" * 22
        pages = {"https://www.youtube.com/@someone": f'"externalId":"{channel}"', f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{'a' * 22}":
                 '<feed><entry><yt:videoId>abc</yt:videoId><media:statistics views="12"/></entry><entry><yt:videoId>def</yt:videoId></entry></feed>'}
        self.assertEqual(nb.public_views("https://www.youtube.com/@someone/streams", pages.__getitem__), {"abc": 12})
        self.assertEqual(nb.public_views("elsewhere", {k: v for k, v in pages.items() if "feeds" in k}.__getitem__), {"abc": 12})  # the channel is remembered


class Labels(Base):
    def label(self, title, sec=600, **more):
        n = self.bring(fresh(1, title, sec, **more))["new"][0]
        return n["type"], n["ticker"], n["sure"]["type"] and n["sure"]["ticker"]

    def test_what_a_title_says(self):
        for title, sec, want in (
            ("GREEN DAY | POWER HOUR", 7000, ("Livestream", "POWER HOUR", True)), ("STOCKS TANKED Today", 600, ("Video", "", False)),
            ("Micron Is Cheap", 170, ("Short", "MU", False)), ("Micron Is Cheap", 900, ("Video", "MU", False)), ("BUY NOW Before It Is Gone", 900, ("Video", "", False)),
            ("FIVE STOCKS I Like", 900, ("Video", "5 STOCKS", False)), ("Baird Cut Nebius Again", 900, ("Video", "NBIS", False)), ("Micron vs Nvidia", 900, ("Video", "MU", False)),
            ("A Long Talk About Micron", 2400, ("Video", "MU", False)), ("Micron | POWER HOUR", 400, ("Video", "MU", False)),
        ):
            self.assertEqual(self.label(title, sec), want, title)

    def test_the_card_decides_unless_the_title_names_another_company(self):
        self.cards = [{"id": "c", "title": "This Stock Is WRONG", "ticker": "HOOD", "date": "2026-07-01"}, {"id": "d", "title": "Micron Is Back", "ticker": "NVDA", "date": "2026-07-01"}, {"id": "e", "title": "Rates Again", "ticker": "MACRO", "date": "2026-07-01"}]
        self.assertEqual(self.label("This stock is WRONG..."), ("Video", "HOOD", True))
        self.assertEqual(self.label("Micron Is Back"), ("Video", "MU", False))
        self.assertEqual(self.label("Rates Again"), ("Video", "MACRO NEWS", False))

    def test_a_rule_earns_trust_and_one_correction_takes_it_back(self):
        def log(rule, how, times=1):
            with nb.with_db() as conn:
                for _ in range(times):
                    conn.execute("INSERT INTO channel_labels (video, part, rule, said, chosen, how, save_id, at) VALUES ('v','ticker',?,'A','A',?,1,1)", (rule, how))
                conn.commit()
        log("one", "yes", nb.EARNED - 1)
        self.assertNotIn("one", nb.trusted())
        log("one", "yes")
        self.assertIn("one", nb.trusted())
        self.assertIn("show", nb.trusted())
        log("one", "no"), log("show", "no")
        self.assertFalse({"one", "show"} & nb.trusted())
        log("none", "yes", 60)
        self.assertNotIn("none", nb.trusted())

    def test_his_own_sheet_brings_its_labels(self):
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in self.old] + [nb._row(fresh(1, "Whatever", ticker="MY BUYS"))])
        sheet = nb.path().read_bytes()
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in self.old])
        n = nb.begin(sheet, "sheet.csv")["new"][0]
        self.assertEqual((n["type"], n["ticker"], nb.ready(n)), ("Video", "MY BUYS", True))


class Saving(Base):
    def test_only_what_is_settled_is_saved_and_the_rest_keeps_waiting(self):
        d = self.bring(fresh(1, "UP WE GO | POWER HOUR", 7000), fresh(2, "Micron Again"), fresh(3, "Getting Scary"))
        self.assertEqual((nb.open_questions(d), "new1" in self.now()), (2, False))
        nb.answer([{"id": "new2", "ok": True}])
        self.assertEqual(nb.save(), {"added": 2, "updated": 12, "waiting": 1})
        self.assertEqual((self.now()["new1"]["ticker"], self.now()["new2"]["ticker"], "new3" in self.now()), ("POWER HOUR", "MU", False))
        self.assertEqual([n["id"] for n in self.bring(fresh(4, "Micron Four"))["new"]], ["new4", "new3"])
        self.assertEqual([v["date"] for v in nb.videos()], sorted((v["date"] for v in nb.videos()), reverse=True))

    def test_the_same_export_twice_keeps_what_he_approved_and_saves_nothing_double(self):
        new = fresh(1, "Micron Again")
        self.bring(new)
        nb.answer([{"id": "new1", "type": "Video", "ticker": "$hood"}])
        n = self.bring(new)["new"][0]
        self.assertEqual((n["ticker"], n["ok"]), ("HOOD", True))
        nb.save()
        d = self.bring(new)
        self.assertEqual((d["new"], d["same"], len(d["changed"])), ([], 13, 0))
        with self.assertRaises(ValueError):
            nb.save()

    def test_undo_puts_back_the_file_and_the_questions(self):
        before = nb.path().read_bytes()
        self.bring(fresh(1, "Micron Again"))
        nb.answer([{"id": "new1", "ok": True}])
        waiting = nb.draft()
        nb.save()
        nb.undo()
        self.assertEqual((nb.path().read_bytes(), nb.draft()), (before, waiting))
        with nb.with_db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM channel_labels").fetchone()["n"], 0)
        with self.assertRaises(ValueError):
            nb.undo()

    def test_undo_keeps_a_label_he_changed_since_and_refuses_after_an_outside_change(self):
        self.bring()
        nb.save()
        nb.set_label("old3", "Video", "NVDA")
        nb.undo()
        self.assertEqual((self.now()["old3"]["ticker"], self.now()["old3"]["views"]), ("NVDA", 1000))
        nb.save()
        nb.path().write_bytes(nb.path().read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "outside"):
            nb.undo()

    def test_a_later_correction_counts_against_the_rule(self):
        self.bring(fresh(1, "UP WE GO | POWER HOUR", 7000))
        nb.save()
        nb.set_label("new1", "Livestream", "NBIS")
        self.assertNotIn("show", nb.trusted())
        self.assertIn("live", nb.trusted())
        nb.set_label("old1", "Video", "NVDA")  # never labeled by a rule, so nobody is to blame
        self.assertEqual(nb.trusted(), {"short", "live", "video", "card"})

    def test_a_bad_answer_is_refused(self):
        self.bring(fresh(1, "Micron Again"))
        for bad in ({"id": "nope", "ok": True}, {"id": "new1", "type": "Movie", "ticker": "MU"}, {"id": "new1", "type": "Video", "ticker": " "}):
            with self.assertRaises(ValueError):
                nb.answer([bad])
        self.assertFalse(nb.draft()["new"][0]["ok"])


class Showing(Base):
    def test_the_charts_add_up(self):
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in [saved(0, views=100), saved(1, views=300), saved(2, kind="Short", views=50, ticker="SOFI"), {**saved(3, views=10), "date": "2025-06-01"}]])
        o = nb.overview(nb.videos(), ["MU", "SOFI"])
        y, month = o["periods"][0], o["periods"][0]["months"][0]["kinds"]
        self.assertEqual(([p["label"] for p in o["periods"]], y["kinds"]["Video"]["views"], y["kinds"]["Short"]["n"], y["all"]["n"], o["periods"][1]["thin"]), (["2026 to Aug 26", "2025"], 200, 1, 3, True))
        self.assertEqual(({t: month[t]["n"] for t in nb.TYPES}, {k: v["views"] for k, v in month["Video"]["lines"].items()}, month["Video"]["all"]), ({"Video": 2, "Livestream": 0, "Short": 1}, {"MU": 200, "SOFI": None}, {"watch": 100, "rev": 9, "subs": 10}))
        self.assertEqual((nb.overview([], ["MU"])["periods"], nb.overview([], ["MU"])["read"]), ([], ""))

    def test_totals_are_not_rounded_before_the_page_adds_them_up(self):
        vs = [{**nb.videos()[0], "id": k, "type": k, "rev": 1.4, "watch": 10.4} for k in nb.TYPES]
        m = nb.overview(vs, [])["periods"][0]["months"][0]["kinds"]
        self.assertEqual([round(sum(m[k]["all"][q] for k in nb.TYPES)) for q in ("rev", "watch")], [4, 31])

    def test_no_average_mixes_the_two_ways_of_counting(self):
        on = lambda i, date, views, **more: fresh(i, f"Micron {i}", date=date, views=views, **more)
        vs = [on(1, "2026-08-26", 100), on(2, "2026-08-27", 900), on(3, "2026-09-02", 1100), on(4, "2025-08-30", 50)]
        o = nb.overview(vs, ["MU"], dt.date(2026, 9, 20))
        self.assertEqual([(p["key"], p["new"], p["kinds"]["Video"]["views"], [(m["month"], m["part"]) for m in p["months"]]) for p in o["periods"]],
                         [("new", True, 1000, [("2026-08", "from"), ("2026-09", "")]), ("2026", False, 100, [("2026-08", "to")]), ("2025", False, 50, [("2025-08", "")])])
        self.assertEqual([(y["label"], y["all"]["views"]) for y in o["years"]], [("2026 since Aug 27", 1000), ("2026 to Aug 26", 100), ("2025", 50)])
        self.assertEqual([m["month"] for m in o["long"]], ["2025-08", "2026-08", "2026-09"])
        o = nb.overview(vs + [on(5, "2027-01-04", 2000)], ["MU"], dt.date(2027, 1, 20))
        self.assertEqual([(p["key"], p["label"], p["kinds"]["Video"]["n"]) for p in o["periods"]],
                         [("new", "Since Aug 27, 2026", 3), ("2027", "2027", 1), ("2026new", "2026 since Aug 27", 2), ("2026", "2026 to Aug 26", 1), ("2025", "2025", 1)])

    def test_the_year_of_the_change_can_be_seen_in_one_piece(self):
        on = lambda i, date, views, engaged, **more: fresh(i, f"Micron {i}", date=date, views=views, engaged=engaged, **more)
        vs = [on(1, "2026-02-03", 100, 100), on(2, "2026-08-26", 300, 300), on(3, "2026-08-27", 900, 500), on(4, "2026-12-02", 1100, 700), on(5, "2025-08-30", 50, 50)]
        o = nb.overview(vs, ["MU"], dt.date(2026, 12, 31))
        w, apart = o["whole"], [p for p in o["years"] if p["key"].startswith("2026")]
        self.assertEqual((w["label"], w["new"], w["all"]["n"], w["kinds"]["Video"]["engaged"], [(m["month"], m["part"], m["kinds"]["Video"]["n"]) for m in w["months"]]),
                         ("2026", False, 4, 400, [("2026-02", "", 1), ("2026-08", "", 2), ("2026-12", "", 1)]))
        self.assertEqual({k: sum(p["all"]["all"][k] for p in apart) for k in ("watch", "rev", "subs")}, w["all"]["all"])
        self.assertEqual((o["alike"], [p["key"] for p in o["periods"]]), (True, ["new", "2026", "2025"]))  # without the switch it's all as before
        self.assertFalse(nb.overview([*vs, on(6, "2026-03-01", 70, None)], ["MU"])["alike"])
        self.assertIsNone(nb.overview(vs[2:], ["MU"])["whole"])  # nothing was split

    def test_a_month_says_when_it_is_not_finished(self):
        vs = [fresh(i, f"Micron {i}", date=f"2026-{m:02}-05") for i, m in enumerate((10, 11, 12))]
        states = lambda today, read: [m["open"] for m in nb.overview(vs, ["MU"], today, read)["periods"][0]["months"]]
        self.assertEqual(states(dt.date(2026, 12, 25), dt.date(2026, 12, 25)), ["", "", "running"])
        self.assertEqual(states(dt.date(2026, 12, 25), dt.date(2026, 11, 30)), ["", "early", "running"])
        self.assertEqual(states(dt.date(2027, 1, 20), dt.date(2027, 1, 3)), ["", "", "early"])
        self.assertEqual(states(dt.date(2027, 1, 20), dt.date(2027, 1, 7)), ["", "", ""])

    def test_livestreams_are_split_by_their_most_frequent_shows(self):
        shows = ["POWER HOUR"] * 4 + ["FIESTA FRIDAY"] * 3 + ["SOLO"]
        vs = [fresh(i, s, 7000, date=f"2026-10-{i + 1:02}", type="Livestream", ticker=s) for i, s in enumerate(shows)] + [fresh(20, "Micron", date="2026-10-20")]
        p = nb.overview(vs, ["MU"])["periods"][0]["kinds"]
        self.assertEqual((p["Livestream"]["lines"], [r["ticker"] for r in p["Livestream"]["by"]], p["Video"]["lines"], p["Short"]["n"]), (["POWER HOUR", "FIESTA FRIDAY"], ["POWER HOUR", "FIESTA FRIDAY", "SOLO"], ["MU"], 0))

    def test_the_day_the_numbers_are_from_is_the_day_of_the_export(self):
        self.assertEqual((nb.taken([]), nb.taken(nb.videos()).isoformat()), (None, self.old[-1]["date"]))
        self.bring()
        nb.save()
        self.assertEqual(nb.taken(nb.videos()), dt.date.today() if dt.date.today().isoformat() > self.old[-1]["date"] else dt.date.fromisoformat(self.old[-1]["date"]))
        nb.undo()
        self.assertEqual(nb.taken(nb.videos()).isoformat(), self.old[-1]["date"])

    def test_engaged_views_are_kept_when_the_export_has_them(self):
        self.assertFalse(self.bring()["engaged"])
        head = EXPORT.replace("Views,", "Views,Engaged views,", 1)
        put = lambda e, n: line(e).replace(f",{e['views']},", f",{e['views']},{n},", 1)
        d = nb.begin((head + put(self.old[0], 5000) + "".join(put(e, 700) for e in self.old[1:])).encode(), "x")
        self.assertEqual((d["engaged"], len(d["changed"]), [h["why"] for h in d["held"]]), (True, 11, ["More engaged views than views"]))
        nb.save()
        self.assertEqual((self.now()["old1"]["engaged"], self.now()["old0"]["engaged"], self.now()["old1"]["views"]), (700, None, 1000))
        self.bring()  # an export without the column leaves them alone
        nb.save()
        self.assertEqual((self.now()["old1"]["engaged"], self.now()["old1"]["views"]), (700, 1010))
        self.assertTrue(nb.overview(nb.videos(), [])["engaged"])

    def test_a_card_shows_its_video_next_to_the_usual(self):
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in self.old] + [nb._row(fresh(1, "Micron Just Did It", date="2026-05-01", views=3000))])
        r = nb.result({"title": "Micron just did it!", "published_at": "2026-05-02T10:00:00"}, nb.videos(), [])
        self.assertEqual((r["views"], r["usual"]["views"], r["early"], r["minutes"], r["by_title"]), (3000, 1000, True, 1.0, True))
        self.assertIsNone(nb.result({"title": "Micron just did it!", "published_at": ""}, nb.videos(), []))

    def test_a_card_is_compared_only_with_videos_counted_the_same_way(self):
        after = [fresh(i, f"Nvidia {i}", date=f"2026-09-{i + 1:02}", views=7000) for i in range(5)]
        vs = self.old + after + [fresh(9, "Micron Just Did It", date="2026-09-20", views=8000)]
        card = {"title": "Micron just did it", "published_at": "2026-09-20"}
        r = nb.result(card, vs, [], dt.date(2026, 10, 1))
        self.assertEqual((r["usual"]["views"], r["of"], r["early"], r["since"]), (7000, 5, False, "2026-08-27"))
        r = nb.result(card, self.old + after[1:] + vs[-1:], [])
        self.assertEqual((r["usual"]["views"], r["of"], r["early"]), (None, 0, True), "four videos don't make a usual one")

    def test_a_card_whose_title_changed_is_found_by_stock_and_day_if_only_one_video_fits(self):
        nb._write(list(nb.COLUMNS), [nb._row(e) for e in self.old] + [nb._row(fresh(1, "Micron Just Did It", date="2026-06-01"))])
        card = {"id": "c", "title": "Something else entirely", "ticker": "MU", "published_at": "2026-06-02"}
        self.assertEqual([nb.result(card, nb.videos(), [])[k] for k in ("id", "by_title")], ["new1", False])
        self.assertIsNone(nb.result(card, nb.videos(), [{"id": "d", "title": "Micron just did it", "ticker": "MU", "date": "2026-06-01"}]))  # that card has it
        for other in ({"ticker": "NVDA"}, {"ticker": "OTHER"}, {"published_at": "2026-06-04"}):
            self.assertIsNone(nb.result({**card, **other}, nb.videos(), []))

    def test_the_rules_are_measured_on_his_own_labels(self):
        by = {r["rule"]: r for r in nb.track_record(nb.videos())}
        self.assertEqual((by["one"]["right"], by["one"]["of"], by["one"]["auto"], by["video"]["of"]), (12, 12, False, 12))
        self.assertEqual(nb.track_record([]), [])


class Page(Base):
    def setUp(self):
        super().setUp()
        self.web = cc.app.test_client()
        for p in (mock.patch.dict(cc.app.config, TESTING=True), mock.patch.object(nb, "public_views", return_value={}), mock.patch.object(cc.plan, "numbers_changed")):
            self.changed = p.start()  # the last one
            self.addCleanup(p.stop)

    def test_from_the_file_to_saved_and_back(self):
        text = (EXPORT + "".join(line(e, views=1010) for e in self.old) + line(fresh(1, "Micron Again"))).encode()
        d = self.web.post("/api/channel/import", data={"file": (io.BytesIO(text), "e.csv")}).get_json()
        self.assertEqual((d["waiting"], len(d["draft"]["changed"])), (1, 12))
        d = self.web.put("/api/channel/check", json={"items": [{"id": "new1", "type": "Video", "ticker": "MU"}]}).get_json()
        self.assertEqual((d["waiting"], self.web.get("/api/channel?count=1").get_json()["waiting"]), (0, 0))
        d = self.web.post("/api/channel/save", json={}).get_json()
        self.assertEqual((d["saved"], d["draft"], d["last"]["undo"]), ({"added": 1, "updated": 12, "waiting": 0}, None, True))
        self.assertEqual(self.web.get("/api/channel").get_json()["videos"], 13)
        self.assertEqual(self.web.put("/api/channel/videos/new1", json={"type": "Short", "ticker": "mu"}).get_json()["video"]["type"], "Short")
        self.assertTrue(self.web.post("/api/channel/undo", json={}).get_json()["draft"])
        self.assertEqual(len(self.web.get("/api/channel/videos").get_json()["videos"]), 12)
        self.assertIsNone(self.web.delete("/api/channel/check").get_json()["draft"])
        self.assertEqual(self.changed.call_count, 3)

    def test_mistakes_get_a_plain_answer(self):
        for r, code in ((self.web.post("/api/channel/import", data={}), 400), (self.web.post("/api/channel/import", data={"file": (io.BytesIO(b"x"), "x.csv")}), 400), (self.web.put("/api/channel/check", json={"items": "x"}), 400),
                        (self.web.post("/api/channel/save", json={}), 400), (self.web.post("/api/channel/undo", json={}), 409), (self.web.put("/api/channel/videos/zzz", json={"type": "Video", "ticker": "MU"}), 400), (self.web.get("/api/producer/projects/zzz/numbers"), 404)):
            self.assertEqual((r.status_code, bool(r.get_json()["error"])), (code, True))


if __name__ == "__main__":
    unittest.main()
