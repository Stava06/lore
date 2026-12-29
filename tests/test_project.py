"""The invented company can have the code of a real project, together with the people who wrote it."""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "company"))

import chat  # noqa: E402
import project  # noqa: E402
import saved  # noqa: E402
from demo import build_company, set_who_works_here  # noqa: E402

from lore.answers import responsible_team  # noqa: E402
from lore.model import NotYet  # noqa: E402
from lore.pipeline import answers_to_come, prepare  # noqa: E402
from tests.helpers import Repo  # noqa: E402

SAME = ("slack.json", "tickets.json", "documents.json", "access.json")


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
            "pull_requests": self.records, "hr": [{"id": who, "name": who, "email": f"{who}@users.noreply.github.com", "active": True, "team": who,
                    "manager": None, "role": "contributor, last seen on 2026-12-11"} for who in sorted(people)],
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

    def test_slack_tickets_and_the_rest_stay(self):
        source = self.company()
        before = {name: (source / name).read_bytes() for name in SAME}
        project.put_code(source, self.code)
        self.assertEqual({name: (source / name).read_bytes() for name in SAME}, before)
        self.assertEqual(sorted(repo.name for repo in (source / "repos").iterdir()), ["docs", "gpu-fast"])
        self.assertFalse((source / "repos.old").exists())

    def test_real_contributors_keep_their_names_and_invented_people_get_no_work(self):
        source = self.company()
        invented = json.loads((source / "hr.json").read_text())
        project.put_code(source, self.code)
        people = json.loads((source / "hr.json").read_text())
        self.assertEqual(people[:len(invented)], invented)
        self.assertEqual(sum(project.is_real(person) for person in people), 7)
        records = json.loads((source / "pull_requests.json").read_text())
        did = {who for record in records for who in (record["author"], *(r["by"] for r in record["reviews"]))}
        self.assertFalse(did & {person["id"] for person in invented})
        found = {record["number"]: record for record in records}
        self.assertEqual(found[3]["author"], "real-guest")
        self.assertIn("It crashes", found[2]["description"])
        self.assertNotIn("mail.example", found[2]["description"])

    def test_a_contributor_can_be_responsible_without_a_team(self):
        source = self.company()
        project.put_code(source, self.code)
        db, _ = self.read_with(source, project.not_yet)
        db.execute("UPDATE ownership SET team = 'real-ann' WHERE service = 'gpu-fast'")
        self.assertEqual(chat.the_team(db, "real-ann"), "real-ann")
        self.assertEqual(chat.the_team(db, "Billing", "The"), "The Billing team")
        self.assertEqual(chat.find_person(db, "What does real-ann know?"), "real-ann")
        self.assertEqual(chat.find_person(db, "who is maya"), "Maya Levin")
        found = chat.company_map(db, source, None, 0, None, took_part=True)
        self.assertTrue(all(person["real"] for person in found["people"]))
        self.assertEqual([s["invented"] for s in found["services"] if s["id"] == "gpu-fast"], [False])
        self.assertFalse({p["id"] for p in chat.story(source)["people"]} & {p["id"] for p in found["people"]})

    def test_the_name_of_a_folder_does_not_find_work_in_another_folder(self):
        self.records[2]["description"] = "Explain gpu-fast"  # a change in docs
        self.write()
        source = self.company()
        project.put_code(source, self.code)
        db, _ = self.read_with(source, project.not_yet)
        db.execute("UPDATE involvement SET kind = 'introduced'")
        found = chat.about_people(db, source, "gpu-fast", "explain gpu-fast", named=True)
        self.assertEqual(found["title"], "real-ann")
        self.assertTrue(all("gpu-fast#" in line for line in found["proof"]), found["proof"])

    def test_only_people_in_the_conversation_are_given_to_the_model(self):
        source = self.company()
        project.put_code(source, self.code)
        (source / "slack.json").write_text(json.dumps([{"date": "2026-12-20", "channel": "engineering", "messages": [
            {"by": "tamar", "text": "real-ann is responsible for gpu-fast now"}]}]))
        given = []
        with patch("lore.statements.read_thread", side_effect=lambda model, thread, services, teams, people:
                   given.append((teams, people)) or {"quote": "", "kind": "none", "service": "none", "team": "none"}):
            self.read_with(source, project.not_yet)
        teams, people = given[0]
        self.assertIn("real-ann", teams)
        self.assertIn("Identity", teams)
        self.assertNotIn("real-bob", teams)
        self.assertEqual(len(people), 12)

    def test_a_contributor_with_the_name_of_an_invented_person_stays_apart(self):
        for record in self.records:
            record["author"] = "maya" if record["author"] == "real-cat" else record["author"]
        self.write()
        source = self.company()
        project.put_code(source, self.code)
        authors = {record["author"] for record in json.loads((source / "pull_requests.json").read_text())}
        self.assertIn("maya-github", authors)
        self.assertNotIn("maya", authors)

    def test_an_update_keeps_who_left_and_adds_new_people(self):
        source = self.company()
        project.put_code(source, self.code)
        set_who_works_here(source, "real-ann")
        self.records.append(pr(12, "docs", "real-new"))
        self.write()
        project.put_code(source, self.code)
        active = {person["id"]: person["active"] for person in json.loads((source / "hr.json").read_text())}
        self.assertFalse(active["real-ann"])
        self.assertTrue(active["real-new"])
        self.assertEqual(len(active), 12 + 8)

    def test_names_of_services(self):
        folders = {"a-x-one": "a/x-one", "b-x-one": "b/x-one", "ggml-src-ggml-cuda": "ggml/src/ggml-cuda",
                   "docs-backend": "docs/backend"}
        names = project.short_names(folders, {})
        self.assertEqual(names, {"a-x-one": "a-x-one", "b-x-one": "b-x-one", "ggml-src-ggml-cuda": "ggml-cuda",
                                 "docs-backend": "docs-backend"})
        self.assertEqual(project.short_names({**folders, "c": "c/ggml-cuda"}, names)["ggml-src-ggml-cuda"], "ggml-cuda")
        # The project calls this service "orders", and its other services use that name in their addresses.
        self.assertEqual(project.short_names({"orders": "src/orders-api"}, {}), {"orders": "orders"})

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
            reading.answer("one", "")
        turns = iter([True, True, False])
        reading.run(lambda: next(turns))
        self.assertEqual(reading.answer("one", ""), {"kind": "one"})
        self.assertEqual(reading.left()[0], 0)
        self.assertTrue((source / "read_by_model.json").exists())
        file.write_text(file.read_text() + '["half a li')
        self.assertEqual(project.Reading(file, source, None).answer("one", ""), {"kind": "one"})

    def test_what_the_map_shows_is_read_before_the_reasons(self):
        reading = project.Reading(self.code / "answers.jsonl", self.company(), None)
        for name, system in (("who", project.SYSTEM.format(part="author", kinds="")), ("why", project.PICK),
                             ("slack", "Who is responsible?")):
            with self.assertRaises(NotYet):
                reading.answer(name, system)
        order = []
        while reading.waiting:
            order.append(reading.waiting.pop(reading.next())[0])
        self.assertEqual(order, ["slack", "who", "why"])

    def test_the_first_reading_waits_for_nothing_and_later_slack_is_asked_at_once_and_kept(self):
        source, file, asked = self.company(), self.code / "answers.jsonl", []
        reading = project.Reading(file, source, lambda *question: asked.append(question) or {"kind": "none"})
        with self.assertRaises(NotYet):
            reading.ask_first("message", "")
        self.assertEqual(asked, [])
        with patch.object(project, "last_update", return_value=("version", "time")):
            self.assertEqual(reading.ask_first("message", ""), {"kind": "none"})
            self.assertEqual(reading.ask_first("message", ""), {"kind": "none"})
        self.assertEqual(len(asked), 1)
        self.assertEqual(reading.left()[0], 0)
        self.assertEqual(project.Reading(file, source, None).answer("message", ""), {"kind": "none"})

    def test_an_answer_that_the_model_already_gave_is_not_asked_again(self):
        reading = project.Reading(self.root / "invented.jsonl", self.company(), None, {saved.key_of("old", ""): {"n": 1}})
        self.assertEqual(reading.ask_first("old", ""), {"n": 1})

    def test_a_busy_model_holds_back_neither_the_switch_nor_the_map(self):
        busy, answer = threading.Event(), threading.Event()
        self.addCleanup(answer.set)

        def slow(*question):
            busy.set()
            answer.wait(60)
            raise URLError("too late")

        def wait_for_the_map(show):
            until = time.monotonic() + 40
            while not show.state()["ready"] and time.monotonic() < until:
                time.sleep(0.1)
            self.assertTrue(show.state()["ready"])
        known = json.loads(saved.FILE.read_text())
        with patch("lore.model.answer_from", slow), patch("lore.model.answer_about_code", None), \
             patch("project.Projects.look", return_value=False), patch.dict(os.environ):
            saved.plain_git()
            show = chat.Show(projects=project.Projects(self.root), code="acme/engine", known=known)
            self.addCleanup(show.close)
            wait_for_the_map(show)
            show.own_message("tamar", "Identity is responsible for gpu-fast now")
            self.assertTrue(busy.wait(20))
            for code in (None, "acme/engine", None):
                began = time.monotonic()
                show.choose_code(code)
                self.assertLess(time.monotonic() - began, 10)
            wait_for_the_map(show)
            self.assertIn("reports-api", [service["id"] for service in show.map()["services"]])
            self.assertFalse(answer.is_set())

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
