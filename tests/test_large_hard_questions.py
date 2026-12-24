"""Check that the answers to the hard questions follow from the company's truth."""

import sys
import unittest
from pathlib import Path

import yaml

LARGE = Path(__file__).parent.parent / "company" / "large"
sys.path.insert(0, str(LARGE))

from truth import Truth  # noqa: E402


class HardQuestionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truth = Truth()
        cls.questions = {q["id"]: q for q in yaml.safe_load(
            (LARGE / "hard_questions.yaml").read_text(encoding="utf-8"))}

    def expect(self, question, items):
        self.assertEqual(sorted(self.questions[question]["expected"]), sorted(items))

    def alone(self, services):
        return {(service, feature): who for (service, feature), who
                in self.truth.can_explain().items() if service in services}

    def test_c01_c02_wrong_records_and_old_access(self):
        self.expect("c01", [f"{s}: {t}" for s, t in self.truth.wrong_records().items()])
        self.expect("c02", [f"{who}: {role}" for who, role in self.truth.left_with_access()])

    def test_c03_c04_c05_who_did_the_work(self):
        self.expect("c03", self.truth.built_or_fixed_by("kobi"))
        self.expect("c04", self.truth.main_author_left()[0])
        (first, most), (_, second) = self.truth.work_for_others(2026).most_common(2)
        self.expect("c05", [first])
        self.assertGreater(most, 2 * second)

    def test_c06_c07_c08_who_understands_what(self):
        everything = self.truth.can_explain()
        self.expect("c06", [f"{s}: {f}" for (s, f), who in everything.items() if who == {"sivan"}])
        catalog = {s for s, found in self.truth.services.items() if found["team"] == "Catalog"}
        self.expect("c07", [f"{s}: {f}" for (s, f), who in self.alone(catalog).items() if not who])
        self.expect("c08", [f"{s}: {f}: {next(iter(who))}" for (s, f), who
                            in self.alone({"dashboard-api", "reports-api"}).items()
                            if len(who) == 1])

    def test_everyone_who_asks_works_here(self):
        for question in self.questions.values():
            self.assertIn(question["asked_by"], self.truth.active)


if __name__ == "__main__":
    unittest.main()
