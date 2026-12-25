"""The publishing texts: an empty AI answer is asked for again, and one video never has two requests running."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import cc_config
import cc_producer as prod

EMPTY = {"conversation_id": "c1", "status": "SUCCESS", "response": "", "json_schema": {"type": "object"}}
GOOD = {"conversation_id": "c2", "structured_output": {"desc_intro": "Hello", "titles": []}}


class EmptyAnswers(unittest.TestCase):
    def ask(self, *answers):
        runs = [mock.Mock(returncode=code, stdout=json.dumps(a), stderr="") for a, code in answers]
        with mock.patch.object(prod, "get_agy_bin", return_value="/x/agy"), mock.patch.object(prod.time, "sleep"), \
             mock.patch.object(prod.subprocess, "run", side_effect=runs) as run:
            try:
                return prod.call_agy("p", {"type": "object"}), run.call_count
            except RuntimeError as e:
                return str(e), run.call_count

    def test_an_empty_answer_is_asked_for_once_more(self):
        self.assertEqual(self.ask((EMPTY, 0), (GOOD, 0)), (("c2", GOOD["structured_output"]), 2))

    def tries(self, *outcomes, **how):
        asked = mock.Mock(side_effect=outcomes)
        with mock.patch.object(prod, "_call_agy_once", asked), mock.patch.object(prod.time, "sleep"):
            try:
                prod.call_agy("Write it.", {}, **how)
            except RuntimeError:
                pass
        return [(c.args[0], c.args[2], c.kwargs.get("alone", False)) for c in asked.call_args_list]

    def test_it_knows_what_is_off_limits_and_goes_on_where_it_stopped(self):
        first, second = self.tries(prod.EmptyAnswer("x", "c1"), ("c1", {}))
        self.assertTrue(first[0].startswith("Write it."))
        self.assertIn("only open files inside your workspace folder", first[0])
        self.assertIn("a plain `ls` works", first[0])
        self.assertEqual(second, (cc_config.AGY_GO_ON, "c1", False))

    def test_a_question_that_holds_everything_gets_a_last_try_without_any_folder(self):
        stopped = [prod.EmptyAnswer("x", "c1"), prod.EmptyAnswer("x", "c1")]
        self.assertEqual(self.tries(*stopped, ("c2", {}), all_in_prompt=True)[2], ("Write it." + cc_config.AGY_NO_TOOLS, "", True))
        self.assertEqual(len(self.tries(*stopped)), 2, "one that needs his files isn't answered without them")

    def test_when_it_cannot_go_on_it_is_asked_again(self):
        self.assertEqual(self.tries(prod.EmptyAnswer("x", "c1"), RuntimeError("no such conversation"), ("c2", {}))[2], ("Write it." + cc_config.AGY_NO_COMMANDS, "", False))
        self.assertEqual(self.tries(prod.EmptyAnswer("x"), ("c2", {}))[1], ("Write it." + cc_config.AGY_NO_COMMANDS, "", False))

    def test_the_last_try_really_has_no_folder(self):
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=json.dumps(GOOD), stderr=""))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(prod, "get_agy_bin", return_value="/x/agy"), mock.patch.object(prod, "get_neon_dir", return_value=Path(d)), mock.patch.object(prod.subprocess, "run", run):
            for alone in (False, True):
                prod._call_agy_once("p", {}, "", 5, alone=alone)
            (usual, last) = run.call_args_list
            self.assertEqual((usual.kwargs["cwd"], "--add-dir" in usual.args[0]), (d, True))
            self.assertNotIn("--add-dir", last.args[0])
            self.assertNotEqual(last.kwargs["cwd"], d)
            self.assertFalse(Path(last.kwargs["cwd"]).exists(), "the empty folder is removed")
            self.assertIn("--sandbox", last.args[0])

    def test_the_whole_script_is_sent(self):
        script = "word " * 2800 + "THE VERY END"
        said = prod._build_publish_prompt({"ticker": "AAA", "title": "T", "script_text": script})
        self.assertIn("THE VERY END", said)
        self.assertIn("(complete)", said)

    def test_two_empty_answers_give_a_plain_message(self):
        text, count = self.ask((EMPTY, 0), (EMPTY, 0))
        self.assertEqual(count, 2)
        self.assertNotIn("{", text)
        self.assertNotIn("structured", text)

    def test_a_good_answer_and_a_real_failure_are_not_repeated(self):
        self.assertEqual(self.ask((GOOD, 0))[1], 1)
        self.assertEqual(self.ask((EMPTY, 1))[1], 1)


class OneAtATime(unittest.TestCase):
    def test_a_second_request_is_ignored_until_the_first_is_done(self):
        go, asked, saved, done = threading.Event(), [], [], threading.Event()

        def answer(*_a, **_k):
            asked.append(1)
            go.wait(5)
            raise RuntimeError("no")

        def save(_pid, **values):
            saved.append(values)
            if values.get("status") == "error":
                done.set()

        with mock.patch.object(prod, "get_project", return_value={"id": "p"}), mock.patch.object(prod, "producer_update", save), \
             mock.patch.object(prod, "_build_publish_prompt", return_value="p"), mock.patch.object(prod, "call_agy", answer):
            self.assertTrue(prod.start_publish_kit_worker("p"))
            self.assertFalse(prod.start_publish_kit_worker("p"))
            go.set()
            self.assertTrue(done.wait(5))
            for _ in range(200):
                if "p" not in prod._PUBLISH_KITS:
                    break
                threading.Event().wait(0.01)
            self.assertNotIn("p", prod._PUBLISH_KITS)
        self.assertEqual(len(asked), 1)
        self.assertTrue(saved[-1]["error_text"].startswith("The YouTube description wasn't written."))

    def test_a_finished_description_clears_an_older_error(self):
        import tempfile
        saved, done = [], threading.Event()

        def save(_pid, **values):
            saved.append(values)
            if "packaging_json" in values:
                done.set()

        with tempfile.TemporaryDirectory() as d, mock.patch.object(prod, "get_project", return_value={"id": "q", "folder_path": d}), \
             mock.patch.object(prod, "producer_update", save), mock.patch.object(prod, "_build_publish_prompt", return_value="p"), \
             mock.patch.object(prod, "call_agy", return_value=("c", dict(GOOD["structured_output"]))):
            self.assertTrue(prod.start_publish_kit_worker("q"))
            self.assertTrue(done.wait(5))
        self.assertEqual(saved[-1]["error_text"], "")


if __name__ == "__main__":
    unittest.main()
