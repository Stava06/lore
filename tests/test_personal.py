import unittest

from lore.database import create
from lore.personal import said_about_themselves, stepped_back, who_is_left, without_a_person, worth_reading

SERVICES = ["identity-api", "billing-api"]


class RulesTest(unittest.TestCase):
    """Rules find who speaks and about what, before the model is asked."""

    def test_a_person_speaks_about_themselves_and_one_service(self):
        for text in ("im not respinsible any more in identity-api", "I handed over billing-api to Ron",
                     "I'm no longer looking after billing-api, Omer has it", "I’m taking over identity-api from Maya"):
            self.assertTrue(worth_reading(text, SERVICES), text)

    def test_everything_else_is_skipped(self):
        for text in ("My team is no longer responsible for billing-api", "Omer said he stopped maintaining billing-api",
                     "I'm not responsible for the outage in billing-api", "I own the billing-api dashboard",
                     "Am I still responsible for billing-api?", "Maybe I should take over billing-api",
                     "I handed over billing-api and identity-api", "I own a cat", "billing-api is slow"):
            self.assertFalse(worth_reading(text, SERVICES), text)


class SteppedBackTest(unittest.TestCase):
    """Maya and Gil are in Identity. Both understand identity-api. Dana is in Reports."""

    def setUp(self):
        self.db = create(":memory:")
        self.addCleanup(self.db.close)
        for who, team, manager in (("Maya", "Identity", "tamar"), ("Gil", "Identity", "tamar"),
                                   ("Dana", "Reports", "tamar"), ("Tamar", "Engineering", None)):
            self.db.execute("INSERT INTO people VALUES (?, ?, '', '', 1, ?, ?)", (who.lower(), who, team, manager))
        self.db.execute("INSERT INTO ownership VALUES ('identity-api', 'Identity', 'registered', '{}', NULL, NULL)")
        for number, who in enumerate(("maya", "gil"), 1):
            self.db.execute("INSERT INTO involvement VALUES ('identity-api', ?, ?, 'author', 'extended', '', '')",
                            (number, who))

    def say(self, who, kind, date="2026-12-10"):
        self.db.execute("INSERT INTO personal VALUES ('identity-api', ?, ?, ?, 'help', 'q')", (who, kind, date))

    def test_someone_else_in_the_team_is_left(self):
        self.say("maya", "stopped")
        self.assertEqual(stepped_back(self.db), {("identity-api", "maya")})
        self.assertEqual(who_is_left(self.db, "identity-api", "Identity"), ["Gil"])
        self.assertEqual(without_a_person(self.db), {})

    def test_nobody_is_left_until_someone_takes_it(self):
        self.say("maya", "stopped")
        self.say("gil", "stopped")
        self.assertEqual(without_a_person(self.db), {"identity-api": {"team": "Identity", "ask": "Tamar"}})
        self.say("gil", "started", "2026-12-11")
        self.assertEqual(without_a_person(self.db), {})
        self.assertEqual(stepped_back(self.db), {("identity-api", "maya")})

    def test_someone_who_had_nothing_to_do_with_it_is_ignored(self):
        self.say("dana", "stopped")
        self.assertEqual(said_about_themselves(self.db), {})


if __name__ == "__main__":
    unittest.main()
