"""An update after a merge must give exactly what reading everything again gives."""

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_server import NOTHING_SAID, fake_model, no_reason

from lore import pipeline, repos
from lore.answers import current_state, who_is, who_knows
from lore.overview import company_overview

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "company"))

from merge import merge  # noqa: E402

DERIVED = ("people", "commits", "services", "pull_requests", "changed_files", "setting_changes",
           "topics", "state", "involvement", "ownership", "statements", "personal", "reasons")


class UpdateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, "company/build.py"], cwd=ROOT, check=True, capture_output=True)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "build"
        shutil.copytree(ROOT / "build", self.source, ignore=shutil.ignore_patterns("lore.*", "slack_*", "slack.status"))
        for target, options in (("lore.understand.understand", {"side_effect": fake_model}),
                                ("lore.statements.read_thread", {"return_value": NOTHING_SAID}),
                                ("lore.gaps.ask", {"side_effect": no_reason})):
            patcher = patch(target, **options)
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepare(self, source=None):
        db, ready = pipeline.prepare(source or self.source)
        self.addCleanup(db.close)
        self.assertTrue(ready)
        return db

    def tables(self, db):
        return {name: db.execute(f"SELECT * FROM {name}").fetchall() for name in DERIVED}

    def noticed(self):
        db = self.prepare()
        return [text for text, in db.execute("SELECT text FROM noticed ORDER BY id")]

    def move_billing(self):
        merge(self.source, "billing-api", "omer", "omer@acme.example", "Move billing-api to Keycloak",
              {"config.yaml": "auth: keycloak\n"}, ticket="IDN-4")

    def test_an_update_equals_a_full_reading(self):
        self.prepare()
        self.move_billing()
        updated = self.tables(self.prepare())
        fresh = self.source.parent / "fresh"
        shutil.copytree(self.source, fresh, ignore=shutil.ignore_patterns("lore.*", "slack_*", "slack.status"))
        self.assertEqual(updated, self.tables(self.prepare(fresh)))

    def test_an_update_reads_only_the_new_commit(self):
        self.prepare()
        self.move_billing()
        asked = []
        real = subprocess.run
        def listen(command, **options):
            asked.append((Path(options["cwd"]).name, command))
            return real(command, **options)
        with patch.object(repos.subprocess, "run", side_effect=listen):
            self.prepare()
        shown = {repo for repo, command in asked if "diff-tree" in command}
        self.assertEqual(shown, {"billing-api"})

    def test_a_merge_is_noticed_and_nothing_else(self):
        self.assertEqual(self.noticed(), [])
        self.move_billing()
        self.assertEqual(self.noticed(),
                         ["billing-api: moved (Replace legacy-auth with Keycloak)"])
        self.assertEqual(len(self.noticed()), 1)

    def test_someone_leaving_is_noticed(self):
        self.prepare()
        path = self.source / "hr.json"
        people = json.loads(path.read_text(encoding="utf-8"))
        next(p for p in people if p["id"] == "maya").update(active=False, team=None)
        path.write_text(json.dumps(people), encoding="utf-8")
        found = self.noticed()
        self.assertIn("Maya Levin does not work here but still has access: keycloak_admin", found)
        self.assertIn("organizations-api/startup.py: nobody who works here understands it now", found)

    def test_work_on_another_branch_is_not_true_yet(self):
        self.prepare()
        merge(self.source, "billing-api", "omer", "omer@acme.example", "Try Keycloak",
              {"config.yaml": "auth: keycloak\n"}, branch="try-it")
        self.assertEqual(self.noticed(), [])

    def test_corrections_and_an_open_reader_survive_an_update(self):
        reader = self.prepare()
        reader.execute("INSERT INTO corrections (service, action, team, person_id, date) "
                       "VALUES ('chat-api', 'confirm', 'Conversations', 'noa', '2026-12-01')")
        reader.commit()
        self.move_billing()
        updated = self.prepare()
        self.assertEqual(updated.execute("SELECT status FROM ownership WHERE service = 'chat-api'")
                         .fetchone(), ("confirmed",))
        self.assertEqual(reader.execute("SELECT COUNT(*) FROM services").fetchone(), (8,))

    def test_an_older_lore_that_holds_the_draft_does_not_block_an_update(self):
        self.prepare()
        stuck = sqlite3.connect(self.source / "lore.db.next")
        self.addCleanup(stuck.close)
        stuck.execute("CREATE TABLE unfinished (id)")
        stuck.execute("BEGIN IMMEDIATE")
        self.move_billing()
        self.assertEqual(len(self.noticed()), 1)

    def test_a_failed_update_lets_go_of_the_draft(self):
        opened, create = [], pipeline.create
        with patch("lore.pipeline.create", side_effect=lambda path: opened.append(create(path)) or opened[0]), \
             patch("lore.pipeline.decide_all", side_effect=ValueError("broken")):
            with self.assertRaises(ValueError):
                pipeline.prepare(self.source)
        with self.assertRaisesRegex(sqlite3.ProgrammingError, "closed"):
            opened[0].execute("SELECT 1")
        self.prepare()

    def test_without_git_lore_answers_from_what_it_learned(self):
        def ask():
            db, ready, problem = pipeline.prepare_to_answer(self.source)
            self.addCleanup(db.close)
            return [who_is(db, self.source, "Maya", True, ready), who_knows(db, self.source, "keycloak", ready),
                    company_overview(db, self.source), current_state(db, self.source)], problem
        before, problem = ask()
        self.assertIsNone(problem)
        shutil.rmtree(self.source / "repos" / "organizations-api" / ".git")
        self.assertEqual(ask(), (before, "The Git history is missing: organizations-api"))
        shutil.rmtree(self.source / "repos")
        after, problem = ask()
        self.assertEqual(after, before)
        self.assertIsNotNone(problem)

    def test_a_folder_without_history_does_not_use_the_project_around_it(self):
        subprocess.run(["git", "init", "--quiet"], cwd=self.source, check=True)
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@acme.example", "commit",
                        "--quiet", "--allow-empty", "-m", "outside"], cwd=self.source, check=True)
        lost = self.source / "repos" / "chat-api"
        self.assertIsNotNone(repos.merged(lost))
        shutil.rmtree(lost / ".git")
        self.assertIsNone(repos.merged(lost))

    def test_watching_reports_each_change_once_and_survives_a_broken_file(self):
        heard, rounds = [], iter([None, self.move_billing, None, self.break_tickets,
                                  self.repair_tickets, None])
        def next_round():
            action = next(rounds, "stop")
            if callable(action):
                action()
            return action != "stop"
        pipeline.watch(self.source, lambda time, text: heard.append(text), 0, next_round)
        self.assertEqual(len(heard), 2, heard)
        self.assertIn("billing-api: moved", heard[0])
        self.assertIn("will try again", heard[1])

    def test_an_older_lore_stops_updating_when_the_code_changes(self):
        heard = []
        with patch.object(pipeline, "code_version", return_value="newer"), \
             patch.object(pipeline, "prepare") as prepare:
            pipeline.watch(self.source, lambda time, text: heard.append(text), 0)
        prepare.assert_not_called()
        self.assertEqual(len(heard), 1)

    def break_tickets(self):
        self.tickets = (self.source / "tickets.json").read_text(encoding="utf-8")
        (self.source / "tickets.json").write_text("[{", encoding="utf-8")

    def repair_tickets(self):
        (self.source / "tickets.json").write_text(self.tickets, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
