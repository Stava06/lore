import json
import tempfile
import unittest
from pathlib import Path

from helpers import Repo
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics


class DetectTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name)
        self.pull_requests = []

    def change(self, service, old, new, ticket=None):
        repo = Repo(self.source / "repos" / service)
        repo.commit("settings.yaml", f"queue: {old}\nport: 80\n")
        repo.commit("settings.yaml", f"queue: {new}\nport: 80\n", "Change queue (#1)")
        self.pull_requests.append(
            {"service": service, "number": 1, "author": "someone", "ticket": ticket})

    def topics(self):
        for name, data in {
            "hr": [], "services": [], "pull_requests": self.pull_requests,
            "tickets": [{"id": "OPS-1", "title": "Replace the old queue"}],
        }.items():
            (self.source / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        db = create(":memory:")
        self.addCleanup(db.close)
        collect(db, self.source)
        detect_topics(db, self.source)
        return db.execute("SELECT name, key, old_value, new_value FROM topics").fetchall()

    def test_two_services_under_one_ticket(self):
        self.change("a-api", "old", "new", "OPS-1")
        self.change("b-api", "old", "new", "OPS-1")
        self.assertEqual(self.topics(), [("Replace the old queue", "queue", "old", "new")])

    def test_three_services_without_a_ticket(self):
        for service in ["a-api", "b-api", "c-api"]:
            self.change(service, "old", "new")
        self.assertEqual(self.topics(), [("queue: old -> new", "queue", "old", "new")])

    def test_changing_a_number_in_many_services_is_not_a_topic(self):
        for service in ["a-api", "b-api", "c-api"]:
            self.change(service, "30", "40", "OPS-1")
        self.assertEqual(self.topics(), [])

    def test_one_service_is_not_a_topic(self):
        self.change("a-api", "old", "new", "OPS-1")
        self.assertEqual(self.topics(), [])

    def test_two_unrelated_changes_are_not_a_topic(self):
        self.change("a-api", "old", "new")
        self.change("b-api", "old", "new")
        self.change("c-api", "old", "other", "OPS-1")
        self.assertEqual(self.topics(), [])


if __name__ == "__main__":
    unittest.main()
