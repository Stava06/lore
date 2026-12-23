"""Check that the built company matches its stories and hides the answers.

Run: uv run python -m unittest discover tests
"""

import json
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
BUILD = ROOT / "build"


def truth(name):
    return yaml.safe_load((ROOT / "company" / name).read_text(encoding="utf-8"))


def built(name):
    return json.loads((BUILD / name).read_text(encoding="utf-8"))


def git(service, *args):
    result = subprocess.run(["git", *args], cwd=BUILD / "repos" / service,
                            check=True, capture_output=True, text=True)
    return result.stdout


class CompanyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["uv", "run", "python", "company/build.py"], cwd=ROOT,
                       check=True, capture_output=True)

    def test_code_matches_the_migration_state(self):
        for service in truth("services.yaml"):
            config = yaml.safe_load(git(service["id"], "show", "HEAD:config.yaml"))
            self.assertEqual(config["auth"], service["auth"], service["id"])

    def test_every_pull_request_is_in_git(self):
        for pr in built("pull_requests.json"):
            log = git(pr["service"], "log", "--format=%s")
            self.assertIn(f"{pr['title']} (#{pr['number']})", log)

    def test_links_point_to_real_people_and_tickets(self):
        people = {person["id"] for person in built("hr.json")}
        tickets = {ticket["id"]: ticket for ticket in built("tickets.json")}
        for pr in built("pull_requests.json"):
            involved = {pr["author"], *pr["approved_by"], *(r["by"] for r in pr["reviews"])}
            self.assertLessEqual(involved, people)
            if pr["ticket"]:
                self.assertLessEqual(tickets[pr["ticket"]]["created"], pr["date"])

    def test_people_worked_here_when_they_took_part(self):
        people = {person["id"]: person for person in truth("people.yaml")}
        for pr in built("pull_requests.json"):
            for who in {pr["author"], *(r["by"] for r in pr["reviews"])}:
                employed = any(
                    str(t["from"]) <= pr["date"] and ("to" not in t or pr["date"] < str(t["to"]))
                    for t in people[who]["teams"])
                self.assertTrue(employed, f"{who} in {pr['service']}#{pr['number']}")

    def test_answers_do_not_leak(self):
        text = "".join(path.read_text(encoding="utf-8") for path in BUILD.glob("*.json"))
        text += "".join(git(s["id"], "log", "-p") for s in built("services.json"))
        for word in ["truth", "author_did", "can_explain", "must_not_suggest", "git_emails"]:
            self.assertNotIn(word, text)
        for service in built("services.json"):
            self.assertEqual(set(service), {"id", "does", "registered_owner"})


if __name__ == "__main__":
    unittest.main()
