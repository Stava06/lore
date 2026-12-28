"""Anyone can run the small company without the local model, and nothing is invented for them."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).parent.parent / "company"))

import chat  # noqa: E402
import saved  # noqa: E402

from lore import model  # noqa: E402
from lore.gaps import shown_reason  # noqa: E402
from lore.pipeline import prepare  # noqa: E402


class SavedAnswersTest(unittest.TestCase):
    def setUp(self):
        for patcher in (patch.dict(os.environ), patch.object(model, "answer_from"),
                        patch("urllib.request.urlopen", side_effect=AssertionError("asked the real model"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        saved.use_saved_answers()

    def test_everything_on_the_page_has_an_answer(self):
        """If this fails after a change to a prompt or a story: uv run python company/saved.py"""
        reasons = {}
        for happened, db, source in saved.visit_everything():
            with self.subTest(happened):
                self.assertIsNotNone(db, "Lore needed an answer that was not saved")
                for question in saved.suggested_questions():
                    chat.reply(db, source, question)
                if "quiet hours" in happened:
                    reasons["slack" in happened] = shown_reason(db, "chat-api", 2)
        self.assertFalse(reasons[False]["known"])
        self.assertIn("woke customers", reasons[True]["quote"])

    def test_a_new_question_has_no_answer(self):
        with self.assertRaises(URLError):
            model.ask("qwen3:8b", "system", {"question": "something new"}, {})

    def test_only_the_same_question_counts(self):
        question = ["qwen3:8b", "system", {"question": "who?"}, {}, False]
        self.assertEqual(saved.key_of(*question), saved.key_of(*question))
        self.assertNotEqual(saved.key_of(*question), saved.key_of("other", *question[1:]))

    def test_the_page_refuses_what_needs_the_model(self):
        with patch.object(chat.Show, "restart"):
            show = chat.Show(saved_answers=True)
        self.assertEqual(show.own_merge(), chat.NEEDS_MODEL)
        self.assertEqual(show.own_message("maya", "hello"), chat.NEEDS_MODEL)

    def test_rules_read_a_new_question(self):
        with patch("chat.watch"):
            show = chat.Show(saved_answers=True)
        self.addCleanup(show.close)
        prepare(show.source)[0].close()
        self.assertEqual(show.ask("customers get an empty file")["title"], "Dana Cohen")
        self.assertEqual(show.ask("Write me a poem")["title"], "I cannot help with that")

    def test_the_file_holds_no_private_paths(self):
        text = saved.FILE.read_text(encoding="utf-8")
        self.assertNotIn("/Users/", text)
        self.assertTrue(all(isinstance(answer, dict) for answer in json.loads(text).values()))


if __name__ == "__main__":
    unittest.main()
