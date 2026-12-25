"""The publishing texts: an empty AI answer is asked for again, and one video never has two requests running."""
import json
import threading
import unittest
from unittest import mock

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

    def test_it_is_told_which_commands_work_and_the_second_time_none(self):
        asked = mock.Mock(side_effect=[prod.EmptyAnswer("x"), ("c", {})])
        with mock.patch.object(prod, "_call_agy_once", asked), mock.patch.object(prod.time, "sleep"):
            prod.call_agy("Write it.", {})
        first, second = (c.args[0] for c in asked.call_args_list)
        self.assertTrue(first.startswith("Write it.") and second.startswith("Write it."))
        self.assertIn("a plain `ls` works", first)
        self.assertIn("not even `ls`", second)
        self.assertNotIn("a plain `ls` works", second)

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
