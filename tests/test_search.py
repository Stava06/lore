"""Search finds a change by some of its words, and says when words are missing."""

import sqlite3
import sys
import unittest
from pathlib import Path

from lore.answers import find_pull_requests
from lore.search import Texts, stem

sys.path.insert(0, str(Path(__file__).parent.parent / "company"))

import questions  # noqa: E402

CHANGES = [("reports-api", 3, "Fix empty file when a report has no rows", "Customers received a broken file.", "+ if not rows:"),
           ("reports-api", 4, "Add currency column to export", "Billing needs the currency.", "+ currency = amount.currency"),
           ("identity-api", 1, "Move identity-api to Keycloak", "Users can sign in again. The export of users is not part of it.",
            "+ auth: keycloak")]


def small_company():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE pull_requests (service, number, date, title, description, ticket, ticket_title, change, text)""")
    db.execute("CREATE TABLE services (id, does)")
    for service, number, title, description, change in CHANGES:
        db.execute("INSERT INTO pull_requests VALUES (?, ?, '2026-01-01', ?, ?, NULL, NULL, ?, ?)",
                   (service, number, title, description, change, f"{service} {number} {title} {description} {change}".lower()))
    db.executemany("INSERT INTO services VALUES (?, ?)", [
        ("reports-api", "Creates reports for customers"), ("identity-api", "Signs users in"), ("billing-api", "Creates invoices for customers")])
    return db


def asked(kind, service=None, change=None, named=False):
    return {"kind": kind, "service": service, "change": change, "named": named, "system": None, "person": None, "team": None}


class SearchTest(unittest.TestCase):
    def test_forms_of_a_word_are_one_word(self):
        for words in (("report", "reports", "reported", "reporting"), ("stop", "stops", "stopped"), ("file", "files"),
                      ("change", "changed", "changes"), ("service", "services")):
            self.assertEqual(len({stem(word) for word in words}), 1, words)

    def test_rare_words_count_more(self):
        texts = Texts({1: ("the server is slow", ""), 2: ("the server has a parser", ""), 3: ("the server is new", "")})
        self.assertEqual(texts.closest("server parser")[0].key, 2)

    def test_code_counts_only_when_nobody_wrote_the_word(self):
        texts = Texts({1: ("currency", ""), 2: ("something else", "currency = 1"), 3: ("more", "amount = 2")})
        self.assertEqual([found.key for found in texts.closest("currency")], [1])
        self.assertEqual([found.key for found in texts.closest("amount")], [3])

    def test_every_word_found_needs_no_note(self):
        found, note = find_pull_requests(small_company(), "currency export")
        self.assertEqual(([row[:2] for row in found], note), ([("reports-api", 4)], None))

    def test_missing_words_are_said(self):
        found, note = find_pull_requests(small_company(), "customers get empty spreadsheet")
        self.assertEqual(found[0][:2], ("reports-api", 3))
        self.assertIn("Not found: spreadsheet", note)

    def test_other_words_find_what_the_question_does_not_say(self):
        self.assertEqual(find_pull_requests(small_company(), "login")[0], [])
        found, note = find_pull_requests(small_company(), "login", ["sign in", "authentication"])
        self.assertEqual(found[0][:2], ("identity-api", 1))
        self.assertIn("Found by other words: sign", note)


class QuestionTest(unittest.TestCase):
    def correct(self, question, **start):
        found = asked(**start)
        questions.correct(small_company(), question, found)
        return found["kind"], found["service"], found["change"]

    def test_a_problem_in_plain_words_finds_who_fixed_it_before(self):
        self.assertEqual(self.correct("customers get an empty file", kind="changes"), ("similar", "reports-api", "reports-api#3"))

    def test_a_word_deep_in_a_description_is_not_enough(self):
        self.assertEqual(self.correct("who understands users", kind="explain"), ("explain", None, None))

    def test_words_correct_the_service_that_the_model_chose(self):
        self.assertEqual(self.correct("who understands the currency", kind="explain", service="identity-api")[1], "reports-api")
        # A name in the question itself is never changed.
        self.assertEqual(self.correct("currency in identity-api", kind="explain", service="identity-api", named=True)[1], "identity-api")

    def test_the_kind_of_question(self):
        for question, start, kind in (
                ("who left the company", "other", "left"), ("people who don't work here anymore", "other", "left"),
                ("Is the documentation up to date?", "other", "documents"), ("Which services have not moved yet?", "other", "state"),
                ("what needs our attention", "attention", "attention"), ("what changed lately", "changes", "changes"),
                ("write me a poem", "other", "other")):
            self.assertEqual(self.correct(question, kind=start)[0], kind, question)
        self.assertEqual(self.correct("reports owner", kind="explain", service="reports-api")[0], "team")
        self.assertEqual(self.correct("who added the currency column", kind="why", change="reports-api#4")[0], "similar")

    def test_a_service_by_what_it_does(self):
        db = small_company()
        self.assertEqual(questions.service_by_words(db, "invoices are wrong"), "billing-api")
        self.assertIsNone(questions.service_by_words(db, "customers are angry"))  # two services say customers


if __name__ == "__main__":
    unittest.main()
