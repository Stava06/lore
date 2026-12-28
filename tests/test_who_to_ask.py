import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "sources"), str(ROOT / "company")]
import chat
import look_back
import measure_who_to_ask as measure

from lore.answers import who_to_ask
from lore.changes import in_groups
from lore.database import create
from lore.suggest import APPROVED, COMMENTED, WROTE, Change, find_files, is_clear, rank

A, B = "shop/cart/total.py", "shop/pay/card.py"


def change(name, day, files, **did):
    return Change(name, day, frozenset(files), did)


def names(asked, *changes):
    return [person for person, *_ in rank({asked}, list(changes))]


class RankTest(unittest.TestCase):
    def test_work_on_the_same_file_counts_more_than_work_elsewhere(self):
        self.assertEqual(names(A, change("1", 1, [A], ann=WROTE), change("2", 1, [B], ben=WROTE),
                               change("3", 1, [B], ben=WROTE)), ["ann", "ben"])

    def test_new_work_counts_more_than_old_work(self):
        self.assertEqual(names(A, change("1", 1, [A], ann=WROTE), change("2", 200, [A], ben=WROTE)), ["ben", "ann"])

    def test_a_comment_counts_more_than_an_approval(self):
        self.assertEqual(names(A, change("1", 1, [A], ann=APPROVED, ben=COMMENTED)), ["ben", "ann"])

    def test_a_new_file_finds_whoever_works_near_it(self):
        self.assertEqual(names("shop/cart/new.py", change("1", 1, [A], ann=WROTE), change("2", 1, [B], ben=WROTE)),
                         ["ann", "ben"])

    def test_far_ahead(self):
        self.assertTrue(is_clear(rank({A}, [change("1", 1, [A], ann=WROTE)])))
        self.assertFalse(is_clear(rank({A}, [change("1", 1, [A], ann=WROTE, ben=APPROVED)])))
        self.assertFalse(is_clear([]))


class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.db = create(":memory:")
        self.addCleanup(self.db.close)
        self.db.executemany("INSERT INTO people VALUES (?, ?, ?, 'Developer', ?, ?, NULL)", [
            (who, who.title(), f"{who}@acme.example", active, "Shop") for who, active in
            (("ann", 1), ("ben", 1), ("gil", 0), ("dan", 1))])
        self.db.execute("INSERT INTO services VALUES ('shop', 'Sells', NULL)")
        self.db.execute("INSERT INTO ownership VALUES ('shop', 'Shop', 'decided', '{}', NULL, NULL)")
        for number, day in ((1, "2026-01-01"), (2, "2026-01-02")):
            self.db.execute("INSERT INTO pull_requests (service, number, date, title) VALUES ('shop', ?, ?, ?)",
                            (number, day, f"Change {number}"))
        self.db.executemany("INSERT INTO changed_files VALUES ('shop', ?, ?)",
                            [(1, "cart/total.py"), (2, "cart/total.py"), (2, "pay/card.py")])
        self.db.executemany("INSERT INTO involvement VALUES ('shop', ?, ?, ?, ?, '', 'rules')", [
            (1, "gil", "author", "introduced"), (1, "ann", "reviewer", "reviewed"),
            (2, "gil", "author", "fixed"), (2, "ben", "reviewer", "approved_only")])

    def test_people_who_left_are_not_suggested_but_mentioned(self):
        found = who_to_ask(self.db, ["shop/cart/total.py"])
        self.assertEqual([person["name"] for person in found["ask"]], ["Ann", "Ben"])
        self.assertEqual(found["knew_it_best_but_left"], ["Gil"])
        self.assertEqual([person["only_approved"] for person in found["ask"]], [False, True])

    def test_someone_who_only_removed_old_code_is_not_suggested(self):
        self.db.execute("INSERT INTO involvement VALUES ('shop', 2, 'dan', 'author', 'cleaned_up', '', 'rules')")
        self.assertNotIn("Dan", [person["name"] for person in who_to_ask(self.db, ["shop"])["ask"]])

    def test_files_are_found_by_a_part_of_their_name(self):
        self.assertEqual(find_files(self.db, ["total.py", "./shop/pay/card.py", "tal.py"]),
                         ({"shop/cart/total.py", "shop/pay/card.py"}, ["tal.py"]))
        self.assertEqual(find_files(self.db, ["shop/cart/new.py"]), ({"shop/cart/new.py"}, []))

    def test_an_unknown_file_is_said(self):
        self.assertEqual(who_to_ask(self.db, ["x.py"]), {
            "found": False, "not_known": ["Lore knows no file or service called x.py."]})


class WarningTest(unittest.TestCase):
    def test_many_files_become_one_sentence(self):
        def said(count):
            return list(in_groups([f"shop/part{n}.py" for n in range(count)], lambda file: "only Ann understands"))
        self.assertEqual(said(1), ["shop/part0.py: only Ann understands it now"])
        self.assertEqual(len(said(3)), 3)
        self.assertEqual(said(12), ["shop: only Ann understands 12 files now, for example part0.py, part1.py"])
        self.assertEqual(chat.plain(None, said(12)[0]),
                         "Only Ann understands 12 files in shop now, for example part0.py, part1.py.")


class LookBackTest(unittest.TestCase):
    def changes(self):
        return [change("1", 1, [A], ann=WROTE, ben=APPROVED), change("2", 2, [A], cat=WROTE, ben=COMMENTED),
                change("3", 3, [A], dan=WROTE, ben=APPROVED), change("4", 4, [A], ben=WROTE)]

    def test_only_earlier_changes_are_seen_and_the_author_is_no_answer(self):
        found = list(measure.cases(self.changes(), 1, 4, lambda file: "shop"))
        self.assertEqual(len(found), 2)  # nobody reviewed the last one
        answered, named, _ = found[0]
        self.assertEqual(set(answered), {"ben"})
        self.assertEqual(set(named["Lore"]), {"ann", "ben"})
        self.assertEqual(named["Git history"], ["ann"])

    def test_the_summary_counts_who_was_right(self):
        found = measure.summary(measure.cases(self.changes(), 1, 4, lambda file: "shop"))
        self.assertEqual(found["pull requests"], 2)
        self.assertEqual(found["methods"]["Git history"]["in the first 1"], 0)
        self.assertEqual(found["methods"]["took part most often in the files"]["in the first 3"], 2)

    def test_reviewers(self):
        def review(login, state, body="", *comments):
            return {"state": state, "body": body, "author": {"__typename": "User", "login": login},
                    "comments": {"nodes": [{"path": "a.py", "body": text} for text in comments]}}
        pr = {"author": {"login": "ann"}, "reviews": {"nodes": [
            review("ben", "APPROVED", "Looks good"), review("cat", "COMMENTED", "", "This breaks when the list is empty"),
            review("cat", "APPROVED"), review("ann", "COMMENTED", "I will change this tomorrow morning"),
            review("ci-bot", "COMMENTED", "All the checks have passed now")]}}
        self.assertEqual(measure.reviewers(pr), {"ben": APPROVED, "cat": COMMENTED})

    def test_a_pull_request_in_two_folders_is_one_change(self):
        db = create(":memory:")
        self.addCleanup(db.close)
        for service in ("web", "api"):
            db.execute("INSERT INTO pull_requests (service, number, date, title) VALUES (?, 7, '2026-01-01', 'Both')", (service,))
            db.execute("INSERT INTO changed_files VALUES (?, 7, 'a.py')", (service,))
            db.execute("INSERT INTO involvement VALUES (?, 7, 'ann', 'author', 'introduced', '', 'rules')", (service,))
            db.execute("INSERT INTO involvement VALUES (?, 7, 'ben', 'reviewer', ?, '', 'rules')",
                       (service, "reviewed" if service == "web" else "approved_only"))
        found, = look_back.whole_changes(db)
        self.assertEqual((found.files, found.did), ({"web/a.py", "api/a.py"}, {"ann": WROTE, "ben": COMMENTED}))


if __name__ == "__main__":
    unittest.main()
