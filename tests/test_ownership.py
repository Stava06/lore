import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import yaml

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.ownership import decide, decide_all
from lore.understand import understand_all

ROOT = Path(__file__).parent.parent
TEAMS = {"Reports", "Billing", "Identity"}


class DecideTest(unittest.TestCase):
    def test_two_kinds_agree(self):
        evidence = {"work": {"Reports": {1}}, "reviews": {"Reports": {2}}}
        self.assertEqual(decide("Growth", TEAMS, evidence, evidence), ("Reports", "decided"))

    def test_a_tie_in_one_kind_does_not_block(self):
        evidence = {"work": {"Reports": {1}, "Billing": {4}},
                    "failures": {"Reports": {3}}, "reviews": {"Reports": {1, 3}}}
        self.assertEqual(decide("Growth", TEAMS, evidence, evidence), ("Reports", "decided"))

    def test_teams_that_lead_in_different_kinds_need_a_manager(self):
        evidence = {"work": {"Billing": {1, 2}}, "failures": {"Reports": {3}},
                    "reviews": {"Reports": {4}}}
        self.assertEqual(decide("Growth", TEAMS, evidence, evidence), ("Reports", "needs_manager"))

    def test_one_pull_request_is_not_enough(self):
        evidence = {"failures": {"Reports": {1}}, "tickets": {"Reports": {1}}}
        self.assertEqual(decide("shared", TEAMS, evidence, evidence)[1], "needs_manager")

    def test_no_evidence(self):
        self.assertEqual(decide("shared", TEAMS, {}, {}), (None, "needs_manager"))

    def test_a_valid_record_is_not_overruled_silently(self):
        evidence = {"work": {"Billing": {1, 2}}, "failures": {"Billing": {3}}}
        self.assertEqual(decide("Reports", TEAMS, evidence, evidence), ("Reports", "needs_manager"))

    def test_a_migration_does_not_challenge_a_valid_record(self):
        migration = {"work": {"Identity": {1, 2}}, "tickets": {"Identity": {1, 2}}}
        self.assertEqual(decide("Reports", TEAMS, migration, {}), ("Reports", "registered"))


class CompanyOwnershipTest(unittest.TestCase):
    def owners(self, **model):
        subprocess.run(["uv", "run", "python", "company/build.py"], cwd=ROOT,
                       check=True, capture_output=True)
        db = create(":memory:")
        self.addCleanup(db.close)
        collect(db, ROOT / "build")
        detect_topics(db, ROOT / "build")
        classify_all(db, ROOT / "build")
        with patch("lore.understand.understand", **model):
            understand_all(db, ROOT / "build")
        decide_all(db, ROOT / "build")
        return {service: (team, status) for service, team, status in
                db.execute("SELECT service, team, status FROM ownership")}

    def test_every_service_gets_the_correct_team(self):
        def answer(model, part, case):
            if part == "reviewer":
                return "reviewed", "test"
            return ("extended" if "currency" in case["title"] else "fixed"), "test"

        found = self.owners(side_effect=answer)
        services = yaml.safe_load((ROOT / "company" / "services.yaml").read_text(encoding="utf-8"))
        self.assertEqual({s: team for s, (team, _) in found.items()},
                         {s["id"]: s["owner"] for s in services})
        decided = {service for service, (_, status) in found.items() if status == "decided"}
        self.assertEqual(decided, {"reports-api", "organizations-api"})

    def test_without_the_model_lore_does_not_guess(self):
        found = self.owners(side_effect=URLError("down"))
        self.assertEqual(found["reports-api"][1], "needs_manager")


if __name__ == "__main__":
    unittest.main()
