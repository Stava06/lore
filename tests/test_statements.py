import unittest

from lore.database import create
from lore.ownership import listen
from lore.statements import check, latest_statement, worth_reading

PEOPLE = {"dafna": {"name": "Dafna", "team": "Engineering"},
          "ofir": {"name": "Ofir", "team": "Checkout"}}
SERVICES = {"loyalty-api": "Gives and spends customer points", "cart-api": "Keeps a cart"}
TEAMS = ["Checkout", "Payments"]


def thread(text, by="dafna"):
    return {"messages": [{"by": by, "text": text}]}


def answer(quote, kind="states", service="loyalty-api", team="Checkout"):
    return {"quote": quote, "kind": kind, "service": service, "team": team}


class CheckTest(unittest.TestCase):
    TEXT = "From now on Checkout looks after points."

    def test_a_service_may_be_described_by_what_it_does(self):
        self.assertEqual(check(answer(self.TEXT), thread(self.TEXT), SERVICES, PEOPLE),
                         ("loyalty-api", "Checkout", "states", "dafna", self.TEXT))

    def test_an_invented_quote_is_ignored(self):
        self.assertIsNone(check(answer("Checkout owns it"), thread(self.TEXT), SERVICES, PEOPLE))

    def test_a_team_or_service_that_was_not_mentioned_is_ignored(self):
        for wrong in (answer(self.TEXT, team="Payments"), answer(self.TEXT, service="cart-api")):
            self.assertIsNone(check(wrong, thread(self.TEXT), SERVICES, PEOPLE))

    def test_we_means_the_team_of_the_writer(self):
        text = "We look after loyalty-api."
        self.assertEqual(check(answer(text), thread(text, "ofir"), SERVICES, PEOPLE)[1], "Checkout")
        self.assertIsNone(check(answer(text), thread(text, "dafna"), SERVICES, PEOPLE))

    def test_fixing_something_is_not_a_statement_about_ownership(self):
        text = "Checkout fixed loyalty-api this morning."
        self.assertEqual(check(answer(text), thread(text), SERVICES, PEOPLE)[2], "suggests")

    def test_everyday_messages_are_not_sent_to_the_model(self):
        self.assertFalse(worth_reading(thread("cart-api is slow today"), SERVICES, TEAMS))
        self.assertTrue(worth_reading(thread("Who owns cart-api?"), SERVICES, TEAMS))


class DecisionTest(unittest.TestCase):
    def setUp(self):
        self.db = create(":memory:")
        self.addCleanup(self.db.close)
        for who, team, manager in (("ofir", "Checkout", "dafna"), ("hila", "Payments", "dafna"),
                                   ("dafna", "Engineering", None)):
            self.db.execute("INSERT INTO people VALUES (?, ?, '', '', 1, ?, ?)",
                            (who, who, team, manager))

    def say(self, team, person, date="2026-05-04", counts=1):
        self.db.execute("INSERT INTO statements VALUES ('x', ?, 'states', ?, ?, 'c', 'q', ?)",
                        (team, person, date, counts))

    def decide(self, registered):
        return listen(self.db, "x", registered, set(TEAMS), set(TEAMS))

    def test_a_clear_statement_decides_when_the_record_is_not_valid(self):
        self.say("Checkout", "dafna")
        self.assertEqual(self.decide("Loyalty"), ("Checkout", "stated"))

    def test_the_newest_statement_wins(self):
        self.say("Payments", "hila", "2026-08-01")
        self.say("Checkout", "ofir", "2026-05-04")
        self.assertEqual(latest_statement(self.db, "x", TEAMS), ("Payments", "hila"))

    def test_a_hint_changes_nothing(self):
        self.say("Checkout", "dafna", counts=0)
        self.assertIsNone(self.decide("Loyalty"))

    def test_a_team_cannot_take_a_service_from_another_team_by_itself(self):
        self.say("Checkout", "ofir")
        self.assertEqual(self.decide("Payments"), ("Payments", "needs_manager"))

    def test_the_manager_of_the_current_team_can_hand_it_over(self):
        self.say("Checkout", "dafna")
        self.assertEqual(self.decide("Payments"), ("Checkout", "stated"))

    def test_a_statement_for_a_closed_team_is_ignored(self):
        self.say("Loyalty", "dafna")
        self.assertIsNone(self.decide("shared"))


if __name__ == "__main__":
    unittest.main()
