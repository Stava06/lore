import json
import tempfile
import unittest
from pathlib import Path

from lore.corrections import NotAllowed, record
from lore.database import create
from lore.ownership import decide_all

PEOPLE = [("dana", "Reports", 1), ("omer", "Billing", 1), ("tamar", "Engineering", 1),
          ("amir", None, 0)]


class CorrectionsTest(unittest.TestCase):
    """reports-api is registered to a closed team, and the evidence points to Reports."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name)
        for name in ("tickets", "pull_requests"):
            (self.source / f"{name}.json").write_text(json.dumps([]), encoding="utf-8")
        self.path = self.source / "lore.db"
        self.start()

    def start(self):
        """Open the database the way every run does, which rebuilds what was collected."""
        self.db = create(self.path)
        self.addCleanup(self.db.close)
        for person, team, active in PEOPLE:
            manager = "tamar" if team in ("Reports", "Billing") else None
            self.db.execute("INSERT INTO people VALUES (?, ?, '', '', ?, ?, ?)",
                            (person, person, active, team, manager))
        self.db.execute("INSERT INTO services VALUES ('reports-api', '', 'Growth')")
        for pr, person, kind in ((1, "dana", "introduced"), (2, "dana", "fixed"),
                                 (3, "omer", "extended")):
            self.db.execute("INSERT INTO involvement VALUES "
                            "('reports-api', ?, ?, 'author', ?, '', 'rules')", (pr, person, kind))
        decide_all(self.db, self.source)

    def say(self, action, person, team=None):
        record(self.db, "reports-api", action, person, team)
        decide_all(self.db, self.source)

    def owner(self):
        return self.db.execute("SELECT team, status, ask FROM ownership").fetchone()

    def test_confirming_settles_it(self):
        self.say("confirm", "dana")
        self.assertEqual(self.owner(), ("Reports", "confirmed", None))

    def test_not_ours_makes_lore_decide_again(self):
        self.say("not_ours", "dana")
        self.assertEqual(self.owner(), ("Billing", "needs_manager", "tamar"))

    def test_the_manager_settles_it_once_and_it_is_remembered(self):
        self.say("not_ours", "dana")
        self.say("assign", "tamar", "Billing")
        self.start()
        self.assertEqual(self.owner(), ("Billing", "confirmed", None))

    def test_a_confirmed_team_that_closed_is_ignored(self):
        self.say("confirm", "dana")
        self.db.execute("UPDATE people SET team = 'Billing' WHERE team = 'Reports'")
        decide_all(self.db, self.source)
        self.assertEqual(self.owner()[0], "Billing")

    def test_only_the_right_people_can_answer(self):
        for action, person, team in (("confirm", "omer", None), ("not_ours", "omer", None),
                                     ("confirm", "amir", None), ("assign", "dana", "Billing"),
                                     ("assign", "tamar", "Growth")):
            with self.assertRaises(NotAllowed, msg=f"{person} {action}"):
                self.say(action, person, team)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM corrections").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()
