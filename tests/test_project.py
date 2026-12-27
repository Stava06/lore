"""The invented company can have the code of a real project, and nothing else about it changes."""

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "company"))

import project  # noqa: E402
from demo import build_company  # noqa: E402

from lore.answers import responsible_team  # noqa: E402
from lore.model import NotYet  # noqa: E402
from lore.pipeline import answers_to_come, prepare  # noqa: E402
from tests.helpers import Repo  # noqa: E402

SAME = ("hr.json", "slack.json", "tickets.json", "documents.json", "access.json")


def pr(number, service, author, title="Work", reviews=(), **more):
    return {"service": service, "number": number, "date": f"2026-12-{number:02}", "author": author, "title": title,
            "description": "", "ticket": None, "approved_by": [], "reviews": list(reviews), **more}


class ProjectTest(unittest.TestCase):
    """A small imported project. No test uses the network or the model."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "projects"
        self.code = self.root / "acme__engine"
        repos = self.code / "lore" / "repos"
        repos.mkdir(parents=True)
        self.records = [
            pr(1, "src-gpu-fast", "real-ann", reviews=[{"by": "real-bob", "comment": "@real-ann this leaks memory, no?"}]),
            pr(2, "src-gpu-fast", "real-ann", "Fix a leak", ticket="issue-7",
               description="Thanks @real-bob and @real-guest\nCo-authored-by: Real Person <real@mail.example>"),
            pr(3, "docs", "real-guest"), pr(4, "docs", "real-cat"), pr(5, "docs", "real-cat"),
            pr(6, "docs", "real-dan"), pr(7, "docs", "real-dan"), pr(8, "docs", "real-eve"), pr(9, "docs", "real-eve"),
            pr(10, "docs", "real-fay"), pr(11, "docs", "real-fay")]
        for service in ("src-gpu-fast", "docs"):
            repo = Repo(repos / service)
            for record in self.records:
                if record["service"] == service:
                    repo.commit(f"f{record['number']}.c", "int x;\n", f"{record['title']} (#{record['number']})")
        self.write()

    def write(self):
        people = {who for record in self.records for who in
                  (record["author"], *(review["by"] for review in record["reviews"]))}
        for name, data in {
            "pull_requests": self.records, "hr": [{"id": who, "name": who} for who in people],
            "tickets": [{"id": "issue-7", "title": "It crashes", "description": "After an hour"}],
            "services": [{"id": "src-gpu-fast", "does": "The files in src/gpu-fast/", "registered_owner": None},
                         {"id": "docs", "does": "The files in docs/", "registered_owner": None}]}.items():
            (self.code / "lore" / f"{name}.json").write_text(json.dumps(data))
        (self.code / "areas.json").write_text(json.dumps({"src-gpu-fast": "src/gpu-fast", "docs": "docs"}))

    def company(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return build_company(folder.name)

    def read_with(self, source, about_code, other=project.not_yet):
        with patch("lore.model.answer_about_code", about_code), patch("lore.model.answer_from", other):
            db, ready = prepare(source)
        self.addCleanup(db.close)
        return db, ready

    def test_only_the_code_changes(self):
        source = self.company()
        before = {name: (source / name).read_bytes() for name in SAME}
        project.put_code(source, self.code)
        self.assertEqual({name: (source / name).read_bytes() for name in SAME}, before)
        self.assertEqual(sorted(repo.name for repo in (source / "repos").iterdir()), ["docs", "gpu-fast"])
        self.assertFalse((source / "repos.old").exists())

    def test_nobody_real_is_named(self):
        source = self.company()
        project.put_code(source, self.code)
        text = (source / "pull_requests.json").read_text()
        self.assertNotIn("real-", text)
        self.assertNotIn("Real Person", text)
        found = {record["number"]: record for record in json.loads(text)}
        self.assertEqual(found[3]["author"], project.OUTSIDE)
        self.assertIn("and someone", found[2]["description"])
        self.assertIn("It crashes", found[2]["description"])

    def test_people_who_work_together_become_one_team(self):
        players = project.choose_players(self.records)
        self.assertEqual(len(players), 6)
        self.assertEqual(sorted(players.values()), sorted([*project.PAIRS[0], *project.PAIRS[1], *project.ALONE]))
        self.assertNotIn("real-guest", players)

    def test_an_update_keeps_who_plays_whom(self):
        first = project.casting(self.code)
        self.records += [pr(n, "docs", "real-new") for n in range(12, 20)]
        self.write()
        self.assertEqual(project.casting(self.code), first)

    def test_names_of_services(self):
        folders = {"a-x-one": "a/x-one", "b-x-one": "b/x-one", "ggml-src-ggml-cuda": "ggml/src/ggml-cuda",
                   "docs-backend": "docs/backend"}
        names = project.short_names(folders, {})
        self.assertEqual(names, {"a-x-one": "a-x-one", "b-x-one": "b-x-one", "ggml-src-ggml-cuda": "ggml-cuda",
                                 "docs-backend": "docs-backend"})
        self.assertEqual(project.short_names({**folders, "c": "c/ggml-cuda"}, names)["ggml-src-ggml-cuda"], "ggml-cuda")

    def test_slack_does_not_wait_for_the_model_to_read_the_code(self):
        source = self.company()
        project.put_code(source, self.code)
        (source / "slack.json").write_text(json.dumps([{"date": "2026-12-20", "channel": "engineering", "messages": [
            {"by": "tamar", "text": "Identity is responsible for gpu-fast now"}]}]))

        def answer(name, system, data, schema, think):
            return {"quote": "Identity is responsible for gpu-fast now", "kind": "states",
                    "service": "gpu-fast", "team": "Identity"}
        with patch("lore.statements.ask", side_effect=lambda *question: answer(*question, False)), \
             patch("lore.personal.ask", side_effect=NotYet):
            db, ready = self.read_with(source, project.not_yet)
        self.assertTrue(ready)
        self.assertEqual(responsible_team(db, "gpu-fast")["services"][0]["team"], "Identity")
        self.assertGreater(answers_to_come(source / "lore.db"), 0)

    def test_answers_about_old_code_are_not_news(self):
        source = self.company()
        project.put_code(source, self.code)
        self.read_with(source, project.not_yet)
        reading = project.Reading(self.code / "answers.jsonl", source, None)
        reading.fresh = {"key": {}}
        reading.hand_over()
        db, ready = self.read_with(source, lambda *question: {"quote": "int x;", "reason": "new", "kind": "introduced",
                                                              "number": 0})
        self.assertTrue(ready)
        self.assertEqual(answers_to_come(source / "lore.db"), 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM noticed").fetchone()[0], 0)

    def test_the_model_reads_in_the_background_and_its_answers_stay(self):
        source, file = self.company(), self.code / "answers.jsonl"
        reading = project.Reading(file, source, lambda *question: {"kind": question[0]})
        with self.assertRaises(NotYet):
            reading.answer("one")
        turns = iter([True, True, False])
        reading.run(lambda: next(turns))
        self.assertEqual(reading.answer("one"), {"kind": "one"})
        self.assertTrue((source / "read_by_model.json").exists())
        file.write_text(file.read_text() + '["half a li')
        self.assertEqual(project.Reading(file, source, None).answer("one"), {"kind": "one"})

    def test_another_code_stops_the_reading(self):
        with self.assertRaises(URLError):
            project.while_needed(lambda *question: "answer", lambda: False)("question")

    def test_only_a_project_name_can_be_imported(self):
        projects = project.Projects(self.root)
        self.assertEqual(projects.state()["ready"], ["acme/engine"])
        with patch("threading.Thread") as thread, patch("shutil.which", return_value="/usr/bin/gh"):
            for name in ("", "llama.cpp", "../x", "a/..", "a/b/c", "-x/y", "a/b;c", "https://github.com/a/b"):
                self.assertIsNotNone(projects.start(name, 50), name)
            self.assertIsNotNone(projects.start("a/b", 7))
            self.assertFalse(thread.called)
            self.assertIsNone(projects.start("ggml-org/llama.cpp", 50))
            self.assertIn("still being read", projects.start("a/b", 50))

    def test_the_next_start_shows_the_same_code(self):
        self.assertIsNone(project.last_choice(self.root))
        project.remember_choice("acme/engine", self.root)
        self.assertEqual(project.last_choice(self.root), "acme/engine")
        shutil.rmtree(self.code)  # the import was deleted
        self.assertIsNone(project.last_choice(self.root))
        project.remember_choice(None, self.root)
        self.assertIsNone(project.last_choice(self.root))

    def test_what_is_missing_is_said(self):
        projects = project.Projects(self.root)
        with patch("shutil.which", return_value=None):
            self.assertIn("gh auth login", projects.start("a/b", 50))
        with patch.object(project, "IMPORTER", self.root / "missing.py"):
            self.assertFalse(projects.read("a/b", "--update"))
        self.assertIn("a/b could not be read", projects.state()["problem"])
        self.assertIsNone(projects.state()["busy"])

    def test_it_looks_for_new_code_and_downloads_only_when_there_is_some(self):
        projects = project.Projects(self.root)
        (self.code / "newest.txt").write_text("c1")
        with patch.object(projects, "newest", return_value="c1"), patch.object(projects, "read") as read:
            self.assertFalse(projects.look("acme/engine"))
            self.assertFalse(read.called)

        def update(name, option):
            projects.busy = None
            self.records.append(pr(20, "docs", "real-ann"))
            self.write()
            return True
        with patch.object(projects, "newest", return_value="c2"), patch.object(projects, "read", side_effect=update):
            self.assertTrue(projects.look("acme/engine"))
        with patch.object(projects, "newest", side_effect=OSError):
            self.assertFalse(projects.look("acme/engine"))
        self.assertIn("did not answer", projects.state()["problem"])


if __name__ == "__main__":
    unittest.main()
