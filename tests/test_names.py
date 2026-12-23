"""Names in a Short are spelled right, and nothing that is right gets changed. No AI."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_db
import cc_glossary as glossary
import cc_names as names
import cc_shorts as sh
import clipcutter as cc

BASE = "http://127.0.0.1:5557"


def said(text):
    return [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, w in enumerate(text.split())]


def spoken(spec):
    return " ".join(w["word"] for w in spec["words"])


def card(**props):
    return {"id": "b1", "kind": "motion", "template": "short_stat_punch", "start": 1, "end": 4, "props": props}


class Names(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(glossary, "GLOSSARY_PATH", self.root / "glossary.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.root / "clipcutter.db"))
        cc_db.init_db()
        self.web = cc.app.test_client()

    def fixed(self, text="", title="", script="", **spec):
        return names.fix({"words": said(text), **spec}, title, script)

    def test_what_went_wrong_in_his_shorts(self):
        for heard, right in (("Bite Dance and", "ByteDance and"), ("buying BIMR if", "buying BMNR if"), ("some BMMP and", "some BMNP and"), ("for Nambias. So", "for Nebius. So"),
                             ("bullish Corwee's bearish", "bullish CoreWeave's bearish"), ("Lutnik having", "Lutnick having"), ("affect Navias and Corvii, but", "affect Nebius and CoreWeave, but")):
            self.assertEqual(spoken(self.fixed(heard)[0]), right)

    def test_titles_and_graphics_keep_their_capitals(self):
        out, title, n = self.fixed("they retire the preferred stock of BitMine", "What is BITMIND's Strategy After 5%?", banner={"headline": "BITMIND'S NEXT MOVE"},
                                   beats=[card(label="BMMP (PREFFERED)", note="Byte Dance pays", value="$1.13B")])
        self.assertEqual((title, out["banner"]["headline"]), ("What is BitMine's Strategy After 5%?", "BITMINE'S NEXT MOVE"))
        self.assertEqual(out["beats"][0]["props"], {"label": "BMNP (PREFERRED)", "note": "ByteDance pays", "value": "$1.13B"})
        self.assertGreater(n, 0)

    def test_right_text_and_settings_are_left_alone(self):
        spec = {"words": said("open AI models have a per-share value and they've said Meta is fine."), "banner": {"headline": "WHY PALANTIR WINS", "accent": "gold"},
                "beats": [card(label="NEBIUS vs Nebius", image="/x/bitmind_1.png", template="short_bite dance", url="https://bitmind.example/a")]}
        out, title, _ = names.fix(spec, "Why Palantir wins")
        self.assertEqual((out["banner"], out["beats"], title), (spec["banner"], spec["beats"], "Why Palantir wins"))
        self.assertIn("open AI models have a per-share", spoken(out))
        self.assertEqual(names.to_check(out, title), [])

    def test_a_name_he_typed_in_a_script_is_right(self):
        out, _, _ = self.fixed("Rothara is a venture and Rothera grew", script="Because Rothera is a joint venture with Robinhood.")
        self.assertEqual(spoken(out), "Rothera is a venture and Rothera grew")
        self.assertEqual(spoken(self.fixed("Sofie Lund called", script="My friend Sofie Lund called me.")[0]), "Sofie Lund called")

    def test_names_from_any_saved_script_are_never_asked_about(self):
        words = {"words": said("Equatys and Flatellite grew")}
        self.assertEqual(len(names.to_check(words)), 2)
        with cc_db.with_db() as conn:
            conn.execute("INSERT INTO producer_projects (id, ticker, title, script_text) VALUES ('p1', 'ASTS', 'T', 'Equatys and Flatellite are names.')")
            conn.commit()
        self.assertEqual(names.to_check(words), [])

    def test_an_unknown_ticker_is_asked_about_and_never_changed(self):
        out, _, _ = self.fixed("NBIX is not NBIS today")
        self.assertEqual(spoken(out), "NBIX is not NBIS today")
        self.assertEqual([(n["word"], n["guess"]) for n in names.to_check(out)], [("NBIX", "NBIS")])

    def test_what_he_types_himself_stays(self):
        job = sh.create_short_job(source_kind="clip", title="T", spec={"words": said("my friend Sam called")})
        sh.update_short_words(job["id"], said("my friend Sophie called"))
        spec, _ = sh.spell_names(sh.get_short_job(job["id"]))
        self.assertEqual(spoken(spec), "my friend Sophie called")

    def test_a_new_short_starts_out_right(self):
        job = sh.create_short_job(source_kind="clip", title="Bitmind buys", spec={"words": said("so Bite Dance rents")})
        self.assertEqual((job["title"], spoken(job["spec"])), ("BitMine buys", "so ByteDance rents"))

    def answer(self, sid, word, right):
        return self.web.post(f"/api/shorts/jobs/{sid}/name", json={"word": word, "right": right}, base_url=BASE, headers={"Origin": BASE})

    def test_his_answer_is_used_now_and_remembered(self):
        job = sh.create_short_job(source_kind="clip", title="T", spec={"words": said("own Distraughton, especially Doomerist"), "beats": [card(label="DISTRAUGHTON'S YEAR")]})
        got = self.web.get(f"/api/shorts/jobs/{job['id']}", base_url=BASE).get_json()
        self.assertEqual([n["word"] for n in got["names"]], ["Distraughton", "Doomerist"])
        got = self.answer(job["id"], "Distraughton", "Astera Labs").get_json()
        self.assertEqual((spoken(got["job"]["spec"]), got["job"]["spec"]["beats"][0]["props"]["label"]), ("own Astera Labs, especially Doomerist", "ASTERA LABS'S YEAR"))
        got = self.answer(job["id"], "Doomerist", "Doomerist").get_json()
        self.assertEqual(got["names"], [])
        later = sh.create_short_job(source_kind="clip", title="T", spec={"words": said("Distraughton and Doomerist again")})
        self.assertEqual((spoken(later["spec"]), sh.names_to_check(later)), ("Astera Labs and Doomerist again", []))
        glossary.save_glossary(glossary.load_glossary())
        self.assertEqual(glossary.right_as_is(), ["doomerist"], "saving the word list keeps his answers")

    def test_a_list_he_said_is_not_mistaken_for_an_echo(self):
        words = said("I like Tesla, OpenAI, Anthropic, xAI, Alibaba, and more")
        self.assertEqual(glossary.strip_prompt_echo_hallucinations(words), (words, 0))

    def test_split_tickers_are_put_back_together(self):
        out, _, n = self.fixed("buy back BM &R shares versus BM&P, not R &D or AT &T or the S &P")
        self.assertEqual((spoken(out), n), ("buy back BMNR shares versus BMNP, not R &D or AT &T or the S &P", 1))
        self.assertEqual((out["words"][2]["start"], out["words"][2]["end"]), (0.6, 1.15))

    def test_what_gets_fixed_by_itself_is_no_question(self):
        self.assertEqual(names.to_check({"words": said("so it rents"), "beats": [card(label="BYTE DANCE")]}), [])

    def test_bad_answers(self):
        self.assertEqual(self.answer("sh_none", "A", "B").status_code, 404)
        job = sh.create_short_job(source_kind="clip", title="T", spec={"words": said("hello")})
        self.assertEqual(self.answer(job["id"], "Hello", " ").status_code, 400)

    def test_a_missing_dictionary_only_stops_the_guessing(self):
        with patch.object(names, "_dictionary", return_value=frozenset()):
            self.assertEqual(names.to_check({"words": said("Zorblax grew")}), [])


if __name__ == "__main__":
    unittest.main()
