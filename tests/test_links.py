"""A link between services needs a line of code that proves it."""

import sqlite3
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from lore.answers import connected_services
from lore.changes import differences
from lore.database import create
from lore.links import all_links, find_links, needed_in, reached
from tests.helpers import Repo

sys.path.insert(0, str(Path(__file__).parent.parent / "company"))

import questions  # noqa: E402

SERVICES = {"shop-api", "login-api", "mail-api", "docs", "src", "src-models"}
PLACES = defaultdict(set, {"tools.py": {("mail-api", "tools.py")}, "same.py": {("mail-api", "same.py"), ("docs", "same.py")},
                           "string.h": {("docs", "string.h")}, "models.h": {("src-models", "models.h"), ("docs", "models/models.h")}})


class LineTest(unittest.TestCase):
    def needs(self, text, file="app.py", service="shop-api"):
        return needed_in(service, file, text, SERVICES, PLACES)

    def test_an_address_of_another_service(self):
        for text in ('LOGIN = "http://login-api"', "url: https://login-api:8080/users", 'get(f"http://login-api/{who}")',
                     "grpc://login-api.internal:50051"):
            self.assertEqual(self.needs(text), "login-api", text)

    def test_what_only_looks_like_a_link(self):
        for text in ('"https://login-api.com/help"', '"https://docs.example.com"', "# see http://login-api", '"http://shop-api/me"',
                     '"http://login-api-old/users"', '"login-api is great"', "config://docs"):
            self.assertIsNone(self.needs(text), text)

    def test_an_import_must_lead_to_one_service(self):
        self.assertEqual(self.needs("from tools import send"), "mail-api")
        self.assertIsNone(self.needs("import same"))  # two services have it
        self.assertIsNone(self.needs("import json"))
        self.assertIsNone(self.needs('#include "string.h"', "a.c"))
        # The path next to the file wins over a similar path somewhere else.
        self.assertEqual(self.needs('#include "models/models.h"', "a.cpp", "src"), "src-models")


class CompanyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        repos = Path(folder.name) / "repos"
        self.db = create(Path(folder.name) / "lore.db")
        self.addCleanup(self.db.close)
        for name, code in (("page-api", 'A = "http://shop-api"\n'), ("shop-api", 'B = "http://login-api"\nC = "http://login-api/x"\n'),
                           ("login-api", "x = 1\n")):
            self.db.execute("INSERT INTO services VALUES (?, '', NULL)", (name,))
            Repo(repos / name).commit("clients.py", code)
        find_links(self.db, repos)

    def test_each_link_has_its_proof(self):
        self.assertEqual(all_links(self.db)["shop-api", "login-api"],
                         {"line": "shop-api/clients.py:1", "text": 'B = "http://login-api"', "times": 2})

    def test_what_may_stop_also_through_others(self):
        found = connected_services(self.db, "login-api")
        self.assertEqual([item["service"] for item in found["needed_by"]], ["shop-api"])
        self.assertEqual([(item["service"], item["through"]) for item in found["may_also_be_affected"]], [("page-api", ["shop-api"])])
        self.assertFalse(connected_services(self.db, "other-api")["found"])

    def test_a_circle_ends(self):
        self.assertEqual(reached({("a", "b"): 1, ("b", "a"): 1}, "a"), {"b": ["a", "b"]})


class NewsTest(unittest.TestCase):
    def test_a_new_link_is_news(self):
        def seen(**more):
            return {"teams": {}, "migrations": {}, "personal": {}, "without_a_person": {}, "alone": {}, "nobody": [],
                    "access": [], "reasons": {}, "documents": {}, **more}
        now = seen(links=["a|b"])
        self.assertEqual(differences(seen(links=[]), now), ["a: needs b"])
        self.assertEqual(differences(now, seen(links=[])), ["a: no longer needs b"])
        self.assertEqual(differences(seen(), now), [])  # Lore learned to see links, and nothing happened

    def test_a_person_is_not_a_link(self):
        db = sqlite3.connect(":memory:")
        for question, kind in (("what breaks if shop-api is down", "links"), ("shop-api is down, who should I talk to", "team")):
            asked = {"kind": "team", "service": "shop-api", "change": None, "named": True, "system": None, "person": None, "team": None}
            questions.correct(db, question, asked)
            self.assertEqual(asked["kind"], kind)


if __name__ == "__main__":
    unittest.main()
