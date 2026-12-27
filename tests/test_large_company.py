"""Check the large company, and that the answers written for it are true.

Lore itself is not used here, so the answers do not depend on what Lore says.
"""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
LARGE = ROOT / "company" / "large"
BUILD = ROOT / "build-large"


def built(name):
    return json.loads((BUILD / name).read_text(encoding="utf-8"))


def git(service, *args):
    return subprocess.run(["git", *args], cwd=BUILD / "repos" / service,
                          check=True, capture_output=True, text=True).stdout


class LargeCompanyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, LARGE / "build_large.py"], cwd=ROOT,
                       check=True, capture_output=True)
        cls.prs = built("pull_requests.json")
        cls.by_title = {pr["title"]: pr for pr in cls.prs}
        cls.hr = {person["id"]: person for person in built("hr.json")}
        cls.questions = yaml.safe_load((LARGE / "questions.yaml").read_text(encoding="utf-8"))
        cls.stories = yaml.safe_load((LARGE / "stories.yaml").read_text(encoding="utf-8"))
        cls.settings = {s["id"]: yaml.safe_load(git(s["id"], "show", "HEAD:config.yaml"))
                        for s in built("services.json")}

    def test_it_is_too_large_to_read_whole(self):
        self.assertGreater(len(self.prs), 400)
        size = sum(path.stat().st_size for path in BUILD.glob("*.json"))
        self.assertGreater(size, 200_000)

    def test_every_pull_request_is_one_commit_on_main(self):
        for service in self.settings:
            titles = git(service, "log", "--reverse", "--format=%s").splitlines()[1:]
            own = sorted((pr for pr in self.prs if pr["service"] == service),
                         key=lambda pr: pr["number"])
            self.assertEqual(titles, [f"{pr['title']} (#{pr['number']})" for pr in own])

    def test_people_worked_here_when_they_took_part(self):
        text = (LARGE / "people.yaml").read_text(encoding="utf-8")
        periods = {p["id"]: [re.search(r" (\S+)\.\.(\S*)", t).groups() for t in p["teams"]]
                   for p in yaml.safe_load(text)}
        tickets = {t["id"]: t for t in built("tickets.json")}
        self.assertEqual(len(tickets), len(built("tickets.json")))
        for pr in self.prs:
            for who in {pr["author"], *pr["approved_by"]}:
                self.assertTrue(any(start <= pr["date"] and (not end or pr["date"] < end)
                                    for start, end in periods[who]), (who, pr["title"]))
            self.assertNotIn(pr["author"], pr["approved_by"])
            if pr["ticket"]:
                self.assertLessEqual(tickets[pr["ticket"]]["created"], pr["date"])

    def test_answers_do_not_leak(self):
        text = "".join(path.read_text(encoding="utf-8") for path in BUILD.glob("*.json"))
        for word in ("expect_hard", "never", "everyday", "registered\"", "answer"):
            self.assertNotIn(f'"{word}', text)
        for question in self.questions:
            self.assertNotIn(question["answer"], text)

    def test_every_source_exists(self):
        places = {"documents", "slack", "access", "hr", "services", "code"}
        for question in self.questions:
            self.assertIn(question["asked_by"], self.hr)
            for source in question["sources"]:
                self.assertTrue(source in places or source in self.by_title, source)

    def test_generated_work_does_not_touch_the_stories(self):
        written = {pr["title"] for pr in self.stories["pull_requests"]}
        subjects = re.compile(
            r"kafka|rabbitmq|redis|memcached|points|round|rank|risk|guest|retry|attempts|brazil"
            r"|photo|settlement|partner key|summary|weekly|twice", re.I)
        for pr in self.prs:
            if pr["title"] not in written:
                self.assertIsNone(subjects.search(f"{pr['title']} {pr['description']}"), pr["title"])

    # --- The answers themselves ---

    def test_b01_rabbitmq(self):
        answer = next(q for q in self.questions if q["id"] == "b01")["answer"].split(". ")[0]
        still = {s for s, found in self.settings.items() if found.get("queue") == "rabbitmq"}
        self.assertEqual(still, set(re.findall(r"[a-z]+-(?:api|worker)", answer)))

    def test_b04_sessions_use_redis_and_the_page_is_old(self):
        self.assertEqual(self.settings["sessions-api"]["store"], "redis")
        page = next(d for d in built("documents.json") if "Signing out" in d["title"])
        self.assertIn("memcached", page["text"])
        self.assertLess(page["last_updated"], self.by_title["Keep sessions in Redis"]["date"])

    def test_b05_only_checkout_worked_on_loyalty_after_it_closed(self):
        late = [pr for pr in self.prs if pr["service"] == "loyalty-api" and pr["date"] > "2026-05-01"]
        self.assertEqual({self.hr[pr["author"]]["team"] for pr in late}, {"Checkout"})

    def test_b09_attempts_have_no_recorded_reason(self):
        change = self.by_title["Update retry settings"]
        self.assertEqual(self.settings["webhooks-api"]["max_attempts"], 3)
        self.assertEqual((change["description"], change["ticket"]), ("", None))
        self.assertFalse(self.hr["kobi"]["active"])

    def test_people_in_the_answers_are_here_or_gone_as_written(self):
        for who in ("idan", "shira", "hagar", "neta", "oren", "hila", "rotem", "ofir"):
            self.assertTrue(self.hr[who]["active"], who)
        for who in ("ben", "yuval", "kobi", "gil", "nir"):
            self.assertFalse(self.hr[who]["active"], who)

    def test_b16_is_not_recorded_anywhere(self):
        text = (BUILD / "pull_requests.json").read_text() + (BUILD / "tickets.json").read_text()
        self.assertNotRegex(text.lower(), r"photo|ocr|scan")


if __name__ == "__main__":
    unittest.main()
