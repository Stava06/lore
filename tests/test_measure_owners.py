import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "sources"))

import measure_owners as measure  # noqa: E402

KEY = """# org/gpu : Ann, ben
*            @boss
/docs/*      @dana   # no subfolders
/src/gpu/    @org/gpu
/src/web/    @org/hidden
/src/web/*.css @Eli
tools/       @omer
/src/free/
"""


class AnswerKeyTest(unittest.TestCase):
    def setUp(self):
        self.rules = measure.read_key(KEY)

    def test_the_last_matching_line_wins(self):
        for file, owners in {
            "README.md": {"boss"},
            "docs/a.md": {"dana"},
            "docs/deep/a.md": {"boss"},
            "src/gpu/deep/a.c": {"ann", "ben"},
            "src/gpu": {"boss"},
            "src/web/a.js": None,           # a team, and its members are not public
            "src/web/a.css": {"eli"},
            "src/web/deep/a.css": None,
            "x/tools/a.sh": {"omer"},
            "src/free/a.c": set(),
        }.items():
            self.assertEqual(measure.owners_of(file, self.rules), owners, file)

    def test_an_area_needs_one_answer_for_most_files(self):
        gpu = ["src/gpu/a.c", "src/gpu/b.c"]
        self.assertEqual(measure.listed_owners([*gpu, "README.md"], self.rules), {"ann", "ben"})
        self.assertIsNone(measure.listed_owners([*gpu, "README.md", "x"], self.rules))
        self.assertIsNone(measure.listed_owners(["src/web/a.js"], self.rules))
        self.assertIsNone(measure.listed_owners(["src/free/a.c"], self.rules))
        self.assertIsNone(measure.listed_owners([], self.rules))


class InterruptedRunTest(unittest.TestCase):
    def test_the_answers_of_the_model_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            for answer in ("kept", "from an older draft"):
                with closing(sqlite3.connect(source / "lore.db.next")) as db, db:
                    db.execute("CREATE TABLE model_answers (reason TEXT)")
                    db.execute("INSERT INTO model_answers VALUES (?)", (answer,))
                measure.keep_answers(source)
            with closing(sqlite3.connect(source / "lore.db")) as db:
                self.assertEqual(db.execute("SELECT reason FROM model_answers").fetchall(), [("kept",)])


class ComparisonTest(unittest.TestCase):
    def row(self, lore, simple, decided=None):
        return {"owners": ["ann"], "named": {"Lore": lore, "most pull requests": simple}, "decided": decided}

    def test_equal_counts_are_ordered_by_name(self):
        self.assertEqual(measure.ranked(["ben", "dana", "ann", "dana"]), ["dana", "ann", "ben"])

    def test_misses_and_not_known_are_counted(self):
        found = measure.summary([
            self.row(["Ann"], ["ben", "ann"], "Ann"), self.row(["ben"], ["ann"], "ben"), self.row([], ["ben"])])
        lore, simple = found["methods"]["Lore"], found["methods"]["most pull requests"]
        self.assertEqual((lore["first name is an owner"], lore["nobody named"]), (1, 1))
        self.assertEqual((simple["first name is an owner"], simple["an owner in the first three"]), (1, 2))
        self.assertEqual((simple["only Lore is right"], simple["only this one is right"]), (1, 1))
        self.assertEqual(found["one responsible person"], {"right": 1, "wrong": 1, "not known": 1})

    def test_chance(self):
        self.assertEqual(measure.sign_test(0, 0), 1.0)
        self.assertEqual(measure.sign_test(5, 0), 0.0625)
        self.assertEqual(measure.sign_test(0, 5), 0.0625)


if __name__ == "__main__":
    unittest.main()
