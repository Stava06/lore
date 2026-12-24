import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.understand import understand, understand_all

ROOT = Path(__file__).parent.parent
CASE = {"title": "Rename", "description": "", "diff": "-old = 1\n+new = 1"}


def reply(kind, quote):
    return {"kind": kind, "quote": quote, "reason": "Because."}


class UnderstandTest(unittest.TestCase):
    """The model is replaced by fixed answers, so these tests check only our code."""

    def test_accepts_a_real_quote_without_the_git_sign(self):
        with patch("lore.understand.ask", return_value=reply("cleaned_up", "new = 1")):
            self.assertEqual(understand("m", "author", CASE)[0], "cleaned_up")

    def test_rejects_an_invented_quote(self):
        with patch("lore.understand.ask", return_value=reply("fixed", "fixes a crash")):
            self.assertEqual(understand("m", "author", CASE)[0], "unclear")

    def test_rejects_a_kind_that_does_not_exist(self):
        with patch("lore.understand.ask", return_value=reply("owner", "new = 1")):
            self.assertEqual(understand("m", "author", CASE)[0], "unclear")


class UnderstandAllTest(unittest.TestCase):
    def setUp(self):
        subprocess.run(["uv", "run", "python", "company/build.py"], cwd=ROOT,
                       check=True, capture_output=True)
        self.db = create(":memory:")
        self.addCleanup(self.db.close)
        collect(self.db, ROOT / "build")
        detect_topics(self.db, ROOT / "build")
        classify_all(self.db, ROOT / "build")

    def kinds(self):
        return [row[0] for row in self.db.execute("SELECT kind FROM involvement ORDER BY rowid")]

    def test_cases_stay_unclear_when_the_model_is_down(self):
        before = self.kinds()
        with patch("lore.understand.ask", side_effect=URLError("down")):
            self.assertFalse(understand_all(self.db, ROOT / "build"))
        self.assertEqual(self.kinds(), before)

    def test_the_model_is_not_asked_twice(self):
        with patch("lore.understand.ask", return_value=reply("fixed", "missing")) as ask:
            understand_all(self.db, ROOT / "build")
            asked = ask.call_count
            self.db.execute("DELETE FROM involvement")
            classify_all(self.db, ROOT / "build")
            understand_all(self.db, ROOT / "build")
            self.assertEqual((asked, ask.call_count), (6, 6))


if __name__ == "__main__":
    unittest.main()
