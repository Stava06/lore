import subprocess
import unittest
from pathlib import Path

import yaml

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics

ROOT = Path(__file__).parent.parent


def correct_answers():
    answers = {}
    for path in (ROOT / "company" / "stories").glob("*.yaml"):
        story = yaml.safe_load(path.read_text(encoding="utf-8"))
        for pr in story["pull_requests"]:
            key = (pr.get("service", story.get("service")), pr["number"])
            answers[*key, "author"] = pr["truth"]["author_did"]
            answers[*key, "reviewer"] = pr["truth"]["reviewer_did"]
    return answers


class ClassifyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["uv", "run", "python", "company/build.py"], cwd=ROOT,
                       check=True, capture_output=True)
        cls.db = create(":memory:")
        cls.addClassCleanup(cls.db.close)
        collect(cls.db, ROOT / "build")
        detect_topics(cls.db, ROOT / "build")
        classify_all(cls.db, ROOT / "build")
        cls.found = {(service, pr, part): kind for service, pr, part, kind in
                     cls.db.execute("SELECT service, pr, part, kind FROM involvement")}

    def test_every_decision_is_correct(self):
        answers = correct_answers()
        self.assertEqual(self.found.keys(), answers.keys())
        decided = {key: kind for key, kind in self.found.items() if kind != "unclear"}
        self.assertEqual(decided, {key: answers[key] for key in decided})

    def test_removing_a_flag_is_not_building_the_feature(self):
        self.assertEqual(self.found["reports-api", 1, "author"], "introduced")
        self.assertEqual(self.found["reports-api", 2, "author"], "cleaned_up")

    def test_unclear_cases_are_left_open(self):
        unclear = {key for key, kind in self.found.items() if kind == "unclear"}
        self.assertEqual(unclear, {
            ("reports-api", 1, "reviewer"), ("reports-api", 3, "author"),
            ("reports-api", 3, "reviewer"), ("reports-api", 4, "author"),
            ("reports-api", 4, "reviewer"), ("organizations-api", 2, "author"),
        })


if __name__ == "__main__":
    unittest.main()
