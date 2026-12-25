"""Title ideas: an empty answer is asked again, and a paid Claude key goes to a model that still exists."""
import io
import json
import subprocess
import unittest
from unittest import mock

import cc_config
import cc_title_lab as tl


class EmptyAnswers(unittest.TestCase):
    def ask(self, *outs):
        ran = mock.Mock(side_effect=[subprocess.CompletedProcess([], 0, o, "") for o in outs])
        with mock.patch.object(tl.subprocess, "run", ran), mock.patch.object(tl.time, "sleep"):
            try:
                return tl._call_agy_json("p", {}, "agy")[0], ran.call_count
            except RuntimeError as e:
                return str(e), ran.call_count

    def test_asked_once_more(self):
        empty, good = json.dumps({"status": "SUCCESS", "response": ""}), json.dumps({"structured_output": {"titles": ["a"]}})
        self.assertEqual(self.ask(good), ({"titles": ["a"]}, 1))
        self.assertEqual(self.ask(empty, good), ({"titles": ["a"]}, 2))
        self.assertEqual(self.ask(empty, empty), ("The AI came back without an answer. Try again in a minute.", 2))

    def test_told_which_commands_work_and_the_second_time_none(self):
        asked = mock.Mock(side_effect=[tl.EmptyAnswer("x"), ({}, "agy")])
        with mock.patch.object(tl, "_call_agy_once", asked), mock.patch.object(tl.time, "sleep"):
            tl._call_agy_json("Write it.", {}, "agy")
        self.assertEqual([c.args[0] for c in asked.call_args_list], ["Write it." + cc_config.AGY_RULES, "Write it." + cc_config.AGY_NO_COMMANDS])


class PaidClaude(unittest.TestCase):
    def ask(self, model, **answer):
        got = io.BytesIO(json.dumps({"content": [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": '{"titles": []}'}], **answer}).encode())
        with mock.patch.object(tl.urllib.request, "urlopen", return_value=got) as sent:
            out = tl._call_anthropic_api_json("p", "key", model)
        return out, json.loads(sent.call_args.args[0].data)

    def test_a_model_that_is_gone_becomes_todays(self):
        for old, new in (("", "claude-sonnet-5-6"), ("claude-sonnet-4-5", "claude-sonnet-5-6"), ("claude-3-7-sonnet-20250219", "claude-sonnet-5-6"), ("claude-sonnet-4-20250514", "claude-sonnet-5-6"), ("claude-opus-4-1", "claude-opus-5-6"),
                         ("claude-haiku-4-5-20251001", "claude-haiku-4-5-20251001"), ("claude-sonnet-4-6", "claude-sonnet-4-6"), ("claude-opus-5-6", "claude-opus-5-6")):
            self.assertEqual(cc_config.current_claude(old), new)

    def test_what_is_sent_and_read(self):
        (data, label), body = self.ask("claude-sonnet-4-5")
        self.assertEqual((data, label, body["model"]), ({"titles": []}, "Claude (claude-sonnet-5-6)", "claude-sonnet-5-6"))
        self.assertNotIn("temperature", body)
        self.assertNotIn("output_config", self.ask("claude-haiku-4-5-20251001")[1])
        for why in ("refusal", "max_tokens"):
            with self.assertRaises(RuntimeError):
                self.ask("", stop_reason=why)


if __name__ == "__main__":
    unittest.main()
