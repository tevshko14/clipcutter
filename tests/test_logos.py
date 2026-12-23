"""Company logos on graphics: the right company, only confirmed logos, and finished graphics keep their look."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import cc_logos as logos
import cc_motion as mot
import cc_short_video as sv
import clipcutter as cc


def png(color="red"):
    buf = io.BytesIO()
    im = Image.new("RGB", (400, 400), color)
    im.putpixel((3, 3), (1, 2, 3))
    im.save(buf, "PNG")
    return buf.getvalue()


class WithLogos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        p = patch.object(mot, "CUSTOM_LOGOS_DIR", Path(self.dir.name))
        p.start()
        self.addCleanup(p.stop)
        for sym in ("NVDA", "NBIS", "META", "NET", "HOOD", "INTC", "BTC", "GOOGL"):
            (Path(self.dir.name) / f"{sym}.png").write_bytes(png())


class Matching(WithLogos):
    def test_names_and_tickers(self):
        for text, sym in {"Nebius (NBIS)": "NBIS", "NVIDIA Counter-Strategy": "NVDA", "Meta Backstop": "META", "NBIS": "NBIS", "$NET": "NET", "Cloudflare": "NET", "Nvidia's bet": "NVDA",
                          "HOOD": "HOOD", "Robinhood (HOOD)": "HOOD", "GOOG": "GOOGL", "BTC-USD": "BTC", "Intel": "INTC", "SpaceX": "SPCX", "ANTH": "ANTHROPIC"}.items():
            self.assertEqual(logos.company(text), sym, text)

    def test_words_are_not_companies(self):
        for text in ("NET INCOME", "Net", "UNDER THE HOOD", "MARKET INTEL", "Metal prices", "Artificial intelligence", "Policy against open AI models", "BUY NOW", "MARKET", "AI", "Regional Cloud Providers", "", None):
            self.assertEqual(logos.company(text), "", text)

    def test_two_companies_get_none(self):
        for text in ("NVDA / AMD", "Amazon & Meta", "Palantir / Anthropic", "Nebius vs CoreWeave", "SB Energy & OpenAI", "Amazon / Big Tech"):
            self.assertEqual(logos.company(text), "", text)

    def test_the_top_stocks(self):
        for text, sym in {"BitMine": "BMNR", "BMNP": "BMNR", "BMNR ETH Holdings": "BMNR", "Ethereum": "ETH", "ETH-USD": "ETH", "ETHUSD": "ETH", "Arm": "ARM", "Arm Holdings": "ARM", "GE Vernova (GEV)": "GEV",
                          "GE Aerospace": "GE", "JP Morgan": "JPM", "J.P. Morgan": "JPM", "JPMorgan Chase": "JPM", "Johnson & Johnson": "JNJ", "Hims & Hers": "HIMS", "McDonald's": "MCD", "Coca-Cola": "KO", "Citi": "C",
                          "Visa (V)": "V", "$V": "V", "$F": "F", "Ford": "F", "Mastercard (MA)": "MA", "Target Corp": "TGT", "MicroStrategy": "MSTR", "MSTR": "MSTR", "C3.ai": "AI", "NuScale (SMR)": "SMR", "Eli Lilly": "LLY",
                          "UnitedHealth Group": "UNH", "Cipher Digital": "CIFR", "Exxon Mobil": "XOM", "Costco": "COST", "UiPath": "PATH", "D-Wave": "QBTS"}.items():
            self.assertEqual(logos.company(text), sym, text)

    def test_everyday_words_bring_up_no_logo(self):
        for text in ("Price Target", "Target", "PRICE TARGET", "TGT", "The Strategy", "STRATEGY", "AI", "AI Demand", "Artificial Intelligence (AI)", "200 MA", "MA", "Moving Average (MA)", "SMR", "Small Modular Reactors (SMR)",
                     "C", "F", "U", "V", "V-Shaped Recovery", "COST", "Cost", "THE PATH", "PATH", "SPOT PRICE", "SPOT", "APP", "Zoom in", "Block", "Arm race", "ARM RACE", "H-1B visa", "Analysts affirm", "SNAP BACK", "Satellite constellation",
                     "Unity government", "Square feet", "Affordable", "Lucid argument", "Circle"):
            self.assertEqual(logos.company(text), "", text)

    def test_a_ticker_field_is_believed_but_a_topic_is_not(self):
        for sym in ("AI", "V", "MA"):
            (Path(self.dir.name) / f"{sym}.png").write_bytes(png())
        self.assertEqual(logos.for_props({"ticker": "V", "title": "Payments"})["marks"], {"v": "V"})
        self.assertEqual(logos.for_props({"rows": [{"ticker": "MA", "value": "1"}]})["marks"], {"ma": "MA"})
        self.assertIsNone(logos.for_props({"ticker": "AI", "title": "Power demand"}))
        self.assertEqual(logos.for_props({"ticker": "AI", "title": "C3.ai"})["marks"], {"c3ai": "AI", "ai": "AI"})

    def test_his_own_logo_works_by_ticker(self):
        self.assertEqual(logos.company("ZETA", ["ZETA"]), "ZETA")
        self.assertEqual(logos.symbol("SpaceX"), "SPCX")
        self.assertEqual(logos.symbol("$zeta"), "ZETA")

    def test_only_confirmed_logos_are_drawn(self):
        got = logos.for_props({"ticker": "NBIS", "leftTitle": "COREWEAVE", "rightTitle": "Nebius Group"})
        self.assertEqual(set(got["files"]), {"NBIS"})
        self.assertEqual(got["marks"], {"nbis": "NBIS", "nebiusgroup": "NBIS"})
        self.assertIsNone(logos.for_props({"ticker": "MARKET", "title": "What to watch"}))

    def test_file_paths_are_not_labels(self):
        self.assertIsNone(logos.for_props({"ticker": "MARKET", "logoPath": "/x/logos/NVDA.png"}))

    def test_a_broken_file_is_left_out(self):
        (Path(self.dir.name) / "NVDA.png").write_bytes(b"not a picture")
        self.assertIsNone(logos.for_props({"ticker": "NVDA"}))

    def test_a_coin_chart_finds_its_logo_by_the_name_it_shows(self):
        self.assertEqual(logos.for_props({"ticker": "BTC-USD"})["marks"]["btc"], "BTC")


class Rendering(WithLogos):
    def cue(self, **more):
        return {"id": "a", "enabled": True, "template": "metric_compare", "status": "planned", "look": "clean", "transparent": False,
                "duration_sec": 6, "props": {"leftTitle": "Nvidia", "leftValue": "1", "rightTitle": "Others", "rightValue": "2"}, **more}

    def test_a_new_graphic_gets_its_logos(self):
        c = self.cue()
        self.assertEqual(mot.apply_look([c]), 1)
        self.assertRegex(c["logos"], r"^NVDA:[0-9a-f]{8}$")
        self.assertNotEqual(mot._cue_hash(c), mot._cue_hash(self.cue()))
        with tempfile.TemporaryDirectory() as d:
            props, staged = mot._stage_cue_media(c, Path(d), "t")
        self.assertEqual(props["logos"]["marks"], {"nvidia": "NVDA"})
        self.assertNotIn("logos", c["props"])
        self.assertEqual(mot.apply_look([c]), 0)

    def test_a_finished_graphic_stays_as_it_is_until_he_renders_it_again(self):
        c = self.cue(status="rendered")
        before = mot._cue_hash(c)
        mot.apply_look([c])
        self.assertEqual((c["status"], mot._cue_hash(c)), ("rendered", before))
        mot.apply_look([c], {"a"})
        self.assertEqual(c["status"], "planned")
        self.assertIn("logos", c)

    def test_a_replaced_logo_shows_the_next_time(self):
        c = self.cue()
        mot.apply_look([c])
        was = c["logos"]
        (Path(self.dir.name) / "NVDA.png").write_bytes(png("blue"))
        mot.apply_look([c])
        self.assertNotEqual(c["logos"], was)
        (Path(self.dir.name) / "NVDA.png").unlink()
        mot.apply_look([c])
        self.assertNotIn("logos", c)

    def test_graphics_that_show_no_company_are_left_alone(self):
        c = self.cue(template="risk_alert_overlay", transparent=True)
        self.assertEqual(mot.apply_look([c]), 0)
        self.assertNotIn("logos", c)
        self.assertEqual(logos.stamp(self.cue(look="")), "")

    def test_shorts_carry_them_too(self):
        p = {"ticker": "NBIS", "title": "x"}
        self.assertEqual(sv._enrich_short_cue_props("short_checklist_save", p)["logos"]["marks"], {"nbis": "NBIS"})
        self.assertNotIn("logos", p)
        self.assertNotIn("logos", sv._enrich_short_cue_props("short_checklist_save", {"ticker": "MARKET"}))


class Screen(WithLogos):
    def setUp(self):
        super().setUp()
        cc.app.config["TESTING"] = True
        self.web = cc.app.test_client()

    def test_add_by_name_then_preview_then_remove(self):
        r = self.web.post("/api/motion/logos", data={"ticker": "SpaceX", "file": (io.BytesIO(png()), "x.png")}, content_type="multipart/form-data").get_json()
        self.assertEqual(r["logo"]["ticker"], "SPCX")
        r = self.web.post("/api/motion/logos/for", json={"props": {"rightTitle": "SpaceX"}}).get_json()
        self.assertEqual(r["logos"]["marks"], {"spacex": "SPCX"})
        self.web.delete("/api/motion/logos/SPCX")
        self.assertIsNone(self.web.post("/api/motion/logos/for", json={"props": {"rightTitle": "SpaceX"}}).get_json()["logos"])
        self.assertIsNone(self.web.post("/api/motion/logos/for", json={"props": "x"}).get_json()["logos"])


if __name__ == "__main__":
    unittest.main()
