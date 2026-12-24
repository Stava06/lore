"""The setup asks once, asks the right people, and what they said is kept."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_server import NOTHING_SAID, fake_model, no_reason

from lore import pipeline
from lore.corrections import NotAllowed
from lore.gaps import shown_reason
from lore.setup import LONGEST, answer, may_answer, open_questions, start

ROOT = Path(__file__).parent.parent


class SetupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, "company/build.py"], cwd=ROOT, check=True, capture_output=True)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "build"
        shutil.copytree(ROOT / "build", self.source, ignore=shutil.ignore_patterns("lore.*"))
        for target, options in (("lore.understand.understand", {"side_effect": fake_model}),
                                ("lore.statements.read_thread", {"return_value": NOTHING_SAID}),
                                ("lore.gaps.ask", {"side_effect": no_reason})):
            patcher = patch(target, **options)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db = self.prepare()
        start(self.db)

    def prepare(self):
        db, ready = pipeline.prepare(self.source)
        self.addCleanup(db.close)
        self.assertTrue(ready)
        return db

    def find(self, service, kind="team"):
        return next((q for q in open_questions(self.db)
                     if (q["service"], q["kind"]) == (service, kind)), None)

    def say(self, question, person, text):
        answer(self.db, question["id"], person, text)
        pipeline.after_a_correction(self.db, self.source)

    def owner(self, db, service):
        return db.execute("SELECT team, status FROM ownership WHERE service = ?", (service,)).fetchone()

    def change_a_source(self):
        path = self.source / "tickets.json"
        tickets = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps([*tickets, {**tickets[0], "id": "NEW-1", "title": "New"}]),
                        encoding="utf-8")

    def test_only_what_lore_could_not_settle_is_asked(self):
        teams = [q["service"] for q in open_questions(self.db) if q["kind"] == "team"]
        self.assertEqual(teams, ["organizations-api", "reports-api"])

    def test_answers_survive_an_update(self):
        self.say(self.find("organizations-api"), "tamar", "yes")
        question = self.find("organizations-api", "reason")
        self.say(question, question["ask"], "The old login stopped getting security fixes.")
        self.change_a_source()
        db = self.prepare()
        self.assertEqual(self.owner(db, "organizations-api"), ("Identity", "confirmed"))
        found = shown_reason(db, "organizations-api", question["pr"])
        self.assertEqual(found["quote"], "The old login stopped getting security fixes.")
        self.assertIn("setup", found["how_we_know"])

    def test_a_skipped_question_is_not_asked_again(self):
        self.say(self.find("reports-api"), "tamar", "  ")
        self.assertIsNone(self.find("reports-api"))
        self.assertEqual(self.owner(self.db, "reports-api"), ("Reports", "decided"))

    def test_what_comes_up_later_is_not_asked(self):
        before = len(open_questions(self.db))
        path = self.source / "services.json"
        services = json.loads(path.read_text(encoding="utf-8"))
        next(s for s in services if s["id"] == "chat-api")["registered_owner"] = "Closed"
        path.write_text(json.dumps(services), encoding="utf-8")
        self.db = self.prepare()
        self.assertFalse(start(self.db))
        self.assertIn(self.owner(self.db, "chat-api")[1], ("decided", "needs_manager"))
        self.assertEqual(len(open_questions(self.db)), before)

    def test_a_manager_can_name_another_team(self):
        self.say(self.find("organizations-api"), "tamar", "reports")
        self.assertEqual(self.owner(self.db, "organizations-api"), ("Reports", "confirmed"))

    def test_wrong_answers_leave_the_question_open(self):
        team, reason = self.find("organizations-api"), self.find("organizations-api", "reason")
        for question, person, text in ((team, "tamar", "No such team"), (team, "amir", "yes"),
                                       (team, "daniel", "yes"), (reason, "amir", "Because."),
                                       (reason, reason["ask"], "x" * (LONGEST + 1))):
            with self.assertRaises(NotAllowed, msg=f"{person}: {text[:20]}"):
                self.say(question, person, text)
        self.assertEqual(self.find("organizations-api"), team)
        self.assertEqual(self.find("organizations-api", "reason"), reason)

    def test_people_who_left_are_never_asked(self):
        for question in open_questions(self.db):
            self.assertNotEqual(question["ask"], "amir")
            self.assertFalse(may_answer(self.db, question, "amir"))


if __name__ == "__main__":
    unittest.main()
