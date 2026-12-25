"""Real figures on the price vs fundamentals card: the sums, when it stays in words, and what Tevis can do about it."""
import datetime as dt
import json
import re
import unittest
from pathlib import Path
from unittest import mock

import cc_factlock as factlock
import cc_figures as fig
import cc_labels as labels
import cc_motion as mot

D = dt.date
TODAY = D(2026, 12, 20)


def quarters(values, first=2024, step=0):
    """Filing rows the way companies file them: three, six and nine months, then the year."""
    out, year, q, start = [], first, 0, 0.0
    ends = [(3, 31), (6, 30), (9, 30), (12, 31)]
    for v in values:
        start = start + v if q else v
        end = D(year, *ends[q])
        out.append({"start": f"{year}-01-01", "end": end.isoformat(), "val": start, "filed": (end + dt.timedelta(days=40)).isoformat()})
        q = (q + 1) % 4
        year += q == 0
    return out


def facts(**tags):
    return {tag: {"units": {"shares" if tag.startswith("Weighted") else "USD": rows}} for tag, rows in tags.items()}


def closes(first, last, start=D(2024, 12, 31), n=80):
    return [(start + dt.timedelta(days=7 * i), first + (last - first) * i / (n - 1)) for i in range(n)]


GROWS = quarters([10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20])  # 46 in 2024, 74 in the twelve months to September 2026


class Sums(unittest.TestCase):
    def test_twelve_months_from_what_is_filed(self):
        got = fig.twelve_months(fig._rows(facts(Revenues=GROWS), "Revenues"))
        self.assertEqual({str(k): v for k, v in got.items()}, {"2024-12-31": 46, "2025-03-31": 50, "2025-06-30": 54, "2025-09-30": 58, "2025-12-31": 62,
                                                              "2026-03-31": 66, "2026-06-30": 70, "2026-09-30": 74})

    def test_a_corrected_figure_counts_and_the_total_beats_a_part(self):
        fixed = [*GROWS, {**GROWS[-1], "val": GROWS[-1]["val"] + 6, "filed": "2026-12-01"}]
        part = quarters([1] * 11)
        with mock.patch.object(fig, "_filings", return_value=facts(RevenuesNetOfInterestExpense=fixed, RevenueFromContractWithCustomerExcludingAssessedTax=part)):
            self.assertEqual(fig._from_filings("ABCD", "revenue")[D(2026, 9, 30)], 80)

    def test_a_line_that_is_no_longer_reported_gives_way(self):
        old, new = quarters([5] * 4), quarters([9] * 11)
        with mock.patch.object(fig, "_filings", return_value=facts(NetIncomeLoss=old, ProfitLoss=new)):
            self.assertEqual(max(fig._from_filings("ABCD", "profit")), D(2026, 9, 30))

    def test_a_split_is_not_new_shares(self):
        q = lambda end, v, filed: {"start": (end - dt.timedelta(days=90)).isoformat(), "end": end.isoformat(), "val": v, "filed": filed}
        rows = facts(WeightedAverageNumberOfDilutedSharesOutstanding=[q(D(2024, 12, 31), 100, "2025-02-10"), q(D(2026, 9, 30), 1100, "2026-11-10")])
        with mock.patch.object(fig, "_filings", return_value=rows):
            self.assertAlmostEqual(fig.more_shares("ABCD", D(2024, 12, 31), [(D(2025, 6, 1), 10.0)]), 0.1)
            self.assertAlmostEqual(fig.more_shares("ABCD", D(2024, 12, 31), []), 10.0)

    def test_the_second_source_counts_only_when_it_agrees_with_the_filings(self):
        filed = {D(2023, 12, 31): 50.0, D(2024, 12, 31): 92.0, D(2025, 12, 31): 530.0}
        ends = ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
        for year, want in ((530.0, 100.0), (700.0, None)):
            def get(url, *_):
                kind = re.search(r"type=(\w+)", url)[1]
                rows = [("2025-12-31", year)] if kind.startswith("annual") else [(e, 25.0) for e in ends]
                return {"timeseries": {"result": [{kind: [{"asOfDate": d, "currencyCode": "USD", "reportedValue": {"raw": v}} for d, v in rows]}]}}
            with mock.patch.object(fig, "_get", get):
                self.assertEqual(fig._from_yahoo("ABCD", "revenue", filed).get(D(2026, 9, 30)), want)


class TheCard(unittest.TestCase):
    def build(self, price=(20, 15), metric="revenue", since="", ahead="business", rows=GROWS, today=TODAY, **more):
        line = more.pop("line", None) or closes(*price)
        with mock.patch.object(fig, "_filings", return_value=facts(Revenues=rows, NetIncomeLoss=rows, **more)), mock.patch.object(fig, "prices", return_value=(line, [])):
            return fig.build("ABCD", metric, since, ahead, today)

    def why(self, **kw):
        with self.assertRaises(fig.NoFigures) as e:
            self.build(**kw)
        return e.exception

    def test_both_lines(self):
        got = self.build()
        self.assertEqual(got["text"], "Revenue +61%, share price \u221225% since December 2024")
        self.assertEqual((got["props"]["business"][0], got["props"]["business"][-1]), ({"date": "2024-12-31", "value": 46}, {"date": "2026-09-30", "value": 74}))
        self.assertEqual(got["props"]["figuresSub"], "Change since December 2024. Revenue through September 2026")

    def test_from_the_moment_he_names(self):
        self.assertEqual(self.build(since="2025-10")["props"]["business"][0]["date"], "2025-09-30")
        self.assertEqual(len(self.build(since="2026-11")["props"]["business"]), 3, "never fewer than three reports")

    def test_figures_that_say_something_else_are_worth_a_look(self):
        opposite, close = self.why(price=(20, 60)), self.why(price=(20, 32))
        self.assertIsInstance(opposite, fig.Contradiction)
        self.assertEqual(str(opposite), "The real figures say the opposite of this card: revenue +61%, share price +200% since December 2024.")
        self.assertIn("hardly any gap", str(close))
        self.assertTrue(self.build(price=(20, 60), ahead="price"))
        self.assertTrue(self.build(price=(20, 60), ahead=fig.ANY) and self.build(price=(20, 32), ahead=fig.ANY), "he asked to see them")

    def test_when_it_stays_in_words(self):
        self.assertIn("too old", str(self.why(today=D(2027, 9, 1))))
        self.assertIn("made a loss", str(self.why(metric="profit", rows=quarters([-10, -11, -12, -13, 14, 15, 16, 17, 18, 19, 20]))))
        self.assertIn("look flat", str(self.why(rows=quarters([1] * 4 + [50] * 7))))
        self.assertIn("no company filings", str(self.why(rows=[])))

    def test_a_company_that_went_public_later_starts_there(self):
        calls = []

        def prices(ticker, start, today):
            calls.append(start)
            if start < D(2025, 5, 2):
                raise fig.TooEarly(D(2025, 5, 2))
            return closes(20, 10, start), []
        with mock.patch.object(fig, "_filings", return_value=facts(Revenues=GROWS)), mock.patch.object(fig, "prices", prices):
            got = fig.build("ABCD", "revenue", today=TODAY)
        self.assertEqual((calls, got["props"]["business"][0]["date"]), ([D(2024, 12, 31), D(2025, 6, 30)], "2025-06-30"))

    def test_more_shares_is_said(self):
        with mock.patch.object(fig, "more_shares", return_value=0.3):
            self.assertIn("30% more shares", self.build()["note"])
            self.assertEqual(self.build(price=(20, 60), ahead="price")["note"], "")


def card(**props):
    return {"id": "c1", "template": fig.CARD, "enabled": True, "status": "planned", "look": "clean", "label": "Gap", "start_sec": 1, "end_sec": 8, "duration_sec": 7,
            "props": {"ticker": "ABCD", "metric": "revenue", "title": "Bigger Business, Lower Price", "topSeries": "Revenue", "bottomSeries": "Price", "gapTitle": "The gap", "gapSub": "Up 12%", **props}}


def made(ticker, metric, since, ahead, today):
    return {"text": "Revenue +61%, share price \u221225% since December 2024", "note": "", "props": {
        "business": [{"date": d, "value": v} for d, v in (("2024-12-31", 46), ("2025-12-31", 62), ("2026-09-30", 74))], "businessName": "Revenue, last 12 months",
        "pricePoints": [20, 18, 15], "priceDates": ["2024-12-31", "2025-12-31", "2026-12-18"], "priceName": f"{ticker} share price", "figuresSub": "Change since December 2024"}}


class OnTheGraphics(unittest.TestCase):
    def test_only_cards_about_price_and_business(self):
        ours, other, words = card(), card(metric=""), {**card(), "words_only": True}
        self.assertEqual(fig.fill([ours, other, words, {"template": "stat_hero", "props": {}}], make=made), 1)
        self.assertTrue(ours["props"]["business"] and ours["figures"]["text"])
        self.assertEqual([("business" in c["props"], c.get("figures")) for c in (other, words)], [(False, None)] * 2)

    def test_a_finished_card_is_left_alone_until_the_stock_changes(self):
        cue, never = card(), mock.Mock(side_effect=AssertionError("asked again"))
        fig.fill([cue], make=made)
        self.assertEqual(fig.fill([cue], missing=True, make=never), 0)
        for key, value in (("ticker", "WXYZ"), ("metric", "profit"), ("since", "2025-10"), ("ahead", "price")):
            cue["props"][key] = value
            asked = mock.Mock(side_effect=made)
            fig.fill([cue], missing=True, make=asked)
            self.assertEqual(asked.call_count, 1, key)
        self.assertEqual(cue["props"]["priceName"], "WXYZ share price")

    def test_figures_that_went_through_the_browser_are_saved_again(self):
        cue = card()
        fig.fill([cue], make=lambda *a: {**made(*a), "props": {**made(*a)["props"], "pricePoints": [20.0, 18.0, 15.0]}})
        cue["props"] = json.loads(json.dumps(cue["props"]).replace(".0", ""))
        cue["props"]["ahead"], cue["status"] = "price", "rendered"
        self.assertEqual(fig.fill([cue], missing=True, make=made), 1)
        self.assertEqual(fig.fill([cue], missing=True, make=made), 0)

    def test_offline_it_stays_in_words_and_tries_again_later(self):
        cue = card()
        cue["status"] = "rendered"
        self.assertEqual(fig.fill([cue], make=mock.Mock(side_effect=OSError("offline"))), 1, "the reason has to be saved")
        self.assertEqual(cue["status"], "rendered", "the picture is still right")
        self.assertTrue(cue["figures"]["retry"])
        self.assertEqual(fig.fill([cue], missing=True, make=made), 1)

    def test_the_figures_are_not_held_against_his_words(self):
        cue = card()
        fig.fill([cue], make=made)
        self.assertEqual(factlock.find_claims(cue), [])
        mot.audit_motion_cues_against_transcript([cue], [{"text": "It is a bigger company now.", "start": 0, "end": 9, "keep": True}], script_text="")
        self.assertEqual(cue["audit_flags"], [])
        labels.review([cue], [{"text": "It is a bigger company now.", "start": 0, "end": 9}])
        self.assertNotIn("label_notes", cue)

    def test_a_number_in_the_title_cant_argue_with_the_lines(self):
        for title, want in (("Business Up 60%, Stock Down", "ABCD: Revenue vs. Share Price"), ("Bigger Than in 2025", None)):
            cue = card(title=title)
            fig.fill([cue], make=made)
            self.assertEqual(cue["props"].get("figuresTitle"), want)

    def test_a_title_he_types_is_the_one_shown(self):
        cue = card(title="Business Up 60%, Stock Down")
        fig.fill([cue], make=made)
        was, cue["props"] = cue["props"], {**cue["props"]}
        fig.own_title(cue, was)
        self.assertIn("figuresTitle", cue["props"])
        cue["props"]["title"] = "Up 61% and Still Cheaper"
        fig.own_title(cue, was)
        self.assertNotIn("figuresTitle", cue["props"])

    def test_the_switch(self):
        cue = card()
        with mock.patch.object(fig, "load_config", return_value={"real_figures": False}):
            self.assertEqual(fig.fill([cue], make=made), 0)
        self.assertNotIn("business", cue["props"])

    def test_switched_off_or_in_the_classic_look_it_goes_back_to_words(self):
        for cfg in ({"real_figures": False}, {"motion_look": "classic"}):
            cue = card()
            fig.fill([cue], make=made)
            with mock.patch.object(fig, "load_config", return_value=cfg):
                self.assertEqual(fig.fill([cue], missing=True, make=made), 1)
                self.assertEqual(fig.fill([cue], missing=True, make=made), 0)
            self.assertNotIn("business", cue["props"])
            self.assertTrue(factlock.find_claims(cue), "its words are checked again")

    def test_the_ai_never_writes_the_figures(self):
        prompt = mot.build_director_prompt([{"text": "SoFi is a bigger company at a lower price.", "start": 0, "end": 9, "keep": True}])
        self.assertIn("never put figures in it", prompt)
        self.assertIn('"metric": "revenue"', prompt)

    def test_the_drawing_side_uses_them(self):
        code = (Path(mot.__file__).parent / "motion_engine" / "src" / "CleanCharts.tsx").read_text(encoding="utf-8")
        body = code.split("export const CleanFigures")[1].split("\nexport const")[0]
        for key in ("business", "businessName", "priceName", "figuresTitle", "figuresSub"):
            self.assertIn(f"p.{key}", body)

    def test_the_buttons(self):
        import clipcutter as cc

        jid, cue = "rc_figures_test", card()
        fig.fill([cue], make=made)
        other = {**card(), "id": "c2", "figures": {"for": "ABCD", "why_not": "x", "look": True}}
        with cc.with_db() as conn:
            conn.execute("INSERT INTO roughcut_jobs (id, status, video_path, analysis_json, motion_json) VALUES (?, 'ready', '/tmp/x.mp4', '{}', ?)", (jid, json.dumps({"cues": [cue, other]})))
            conn.commit()
        self.addCleanup(self.drop, cc, jid)
        with mock.patch.dict(cc.app.config, TESTING=True), mock.patch.object(fig, "build", made):
            put = lambda **d: {c["id"]: c for c in cc.app.test_client().put(f"/api/roughcut/jobs/{jid}/motion", json=d).get_json()["motion"]["cues"]}
            words = put(cue_id="c1", words_only=True)["c1"]
            self.assertEqual((words["words_only"], "business" in words["props"], words["status"]), (True, False, "planned"))
            back = put(cue_id="c1", words_only=False)["c1"]
            self.assertEqual((back.get("words_only"), "business" in back["props"]), (None, True))
            self.assertTrue(put(cue_id="c2", figures_ok=True)["c2"]["figures"]["ok"])
            shown = put(cue_id="c2", figures_show=True)["c2"]
            self.assertTrue(shown["props"]["business"])
            self.assertEqual(shown["props"]["figuresTitle"], "ABCD: Revenue vs. Share Price")

    @staticmethod
    def drop(cc, jid):
        with cc.with_db() as conn:
            conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (jid,))
            conn.commit()


if __name__ == "__main__":
    unittest.main()
