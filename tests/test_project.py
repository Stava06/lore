"""A real project can be shown beside the invented company, and Lore does not say more than it knows."""

import json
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

from lore.pipeline import last_update, prepare  # noqa: E402


class ProjectTest(unittest.TestCase):
    """The invented company stands in for an imported project. No test uses the network."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name) / "projects"
        cls.source = cls.root / "acme__shop" / "lore"
        cls.source.parent.mkdir(parents=True)
        build_company(folder.name).rename(cls.source)
        with patch("lore.model.answer_from", side_effect=AssertionError("asked the model")):
            prepare(cls.source, with_model=False)[0].close()

    def ask(self, what, *more):
        return project.Projects(self.root).ask("acme/shop", what, *more)

    def test_the_rules_are_enough_to_be_ready(self):
        self.assertEqual(project.imported(self.root), ["acme/shop"])
        with patch("lore.pipeline.update", side_effect=AssertionError("read again")):
            prepare(self.source, with_model=False)[0].close()

    def test_a_full_reading_is_still_wanted_later(self):
        with patch("lore.understand.understand", side_effect=URLError("no model")) as asked:
            db, ready = prepare(self.source)
            db.close()
        self.assertTrue(asked.called)
        self.assertFalse(ready)
        prepare(self.source, with_model=False)[0].close()
        self.assertIn("rules only", last_update(self.source / "lore.db")[1])

    def test_the_map(self):
        found = self.ask(project.project_map)
        self.assertLessEqual(len(found["areas"]), project.AREAS)
        self.assertTrue(all(link["person"] in found["people"] for link in found["links"]))
        self.assertEqual(found["count"], 4)  # the numbers start again in every invented service
        self.assertGreater(found["unread"], 0)

    def test_what_the_model_has_not_read_is_not_called_understanding(self):
        with closing(sqlite3.connect(self.source / "lore.db")) as db:
            kinds = {kind for people in project.took_part(db).values() for did in people.values() for kind in did}
        self.assertIn("changed", kinds)
        self.assertNotIn("unclear", kinds)
        self.assertNotIn("approved_only", kinds)

    def test_who_can_help(self):
        area = self.ask(project.who_can_help, "exports reports")
        self.assertIn("Dana Cohen", [person["name"] for person in area["people"]])
        file = self.ask(project.who_can_help, "export.py")
        self.assertTrue(file["title"].endswith("export.py"))
        self.assertIn("Dana Cohen", [person["name"] for person in file["people"]])
        self.assertEqual(self.ask(project.who_can_help, "no-such-thing")["people"], [])
        self.assertEqual(self.ask(project.who_can_help, "  ")["people"], [])

    def test_when_someone_is_not_available(self):
        before = (self.source / "hr.json").read_bytes()
        found = self.ask(project.without, "Dana Cohen")
        reports = next(item for item in found["covered"] if "Creates and exports reports" in item["folder"])
        self.assertNotIn("Dana Cohen", reports["next"])
        self.assertEqual((self.source / "hr.json").read_bytes(), before)  # nobody is marked as gone
        self.assertNotIn("left", json.dumps(found))

    def test_only_a_project_name_can_be_imported(self):
        projects = project.Projects(self.root)
        with patch("threading.Thread") as thread, patch("shutil.which", return_value="/usr/bin/gh"):
            for name in ("", "llama.cpp", "../x", "a/..", "a/b/c", "-x/y", "a/b;c", "https://github.com/a/b"):
                self.assertIsNotNone(projects.start(name, 50), name)
            self.assertIsNotNone(projects.start("a/b", 7))
            self.assertFalse(thread.called)
            self.assertIsNone(projects.start("ggml-org/llama.cpp", 50))
            self.assertIn("still being read", projects.start("a/b", 50))
        self.assertIsNone(projects.ask("not/imported", project.project_map))

    def test_without_the_github_program_it_says_what_to_install(self):
        with patch("shutil.which", return_value=None):
            self.assertIn("gh auth login", project.Projects(self.root).start("a/b", 50))

    def test_a_failed_import_says_why(self):
        projects = project.Projects(self.root)
        projects.busy = "a/b"
        with patch.object(project, "IMPORTER", self.source / "missing.py"):
            projects.read("a/b", 50)
        self.assertIn("a/b could not be read", projects.state()["problem"])
        self.assertIsNone(projects.state()["busy"])


if __name__ == "__main__":
    unittest.main()
