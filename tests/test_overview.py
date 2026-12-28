import json
import tempfile
import unittest
from pathlib import Path

from helpers import Repo

from lore.database import create
from lore.overview import MOST_FILES, company_overview, most_important
from lore.state import remember_today


class OverviewTest(unittest.TestCase):
    """cart-api has two files. Dana is here, Amir has left."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name)
        repo = Repo(self.source / "repos" / "cart-api")
        repo.commit("config.yaml", "store: redis\n")
        repo.commit("limits.py", "x = 1\n")
        repo.commit("sharing.py", "x = 1\n")
        self.db = create(":memory:")
        self.addCleanup(self.db.close)
        for who, active, team in (("Dana", 1, "Checkout"), ("Omer", 1, "Checkout"), ("Amir", 0, None)):
            self.db.execute("INSERT INTO people VALUES (?, ?, '', '', ?, ?, NULL)",
                            (who.lower(), who, active, team))
        self.db.execute("INSERT INTO services VALUES ('cart-api', '', 'Checkout')")
        self.db.execute("INSERT INTO ownership VALUES ('cart-api', 'Checkout', 'registered', '{}', NULL, NULL)")
        self.db.execute("INSERT INTO setting_changes VALUES "
                        "('cart-api', 'a', 'config.yaml', 'store', 'memcached', 'redis')")
        remember_today(self.db, self.source / "repos")
        self.write()

    def write(self, access=None, documents=(), tickets=()):
        for name, data in (("access", access or {}), ("documents", list(documents)),
                           ("tickets", list(tickets))):
            (self.source / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def did(self, who, kind, file, pr):
        self.db.execute("INSERT INTO changed_files VALUES ('cart-api', ?, ?)", (pr, file))
        self.db.execute("INSERT INTO involvement VALUES ('cart-api', ?, ?, 'author', ?, '', '')",
                        (pr, who, kind))

    def look(self, key):
        return company_overview(self.db, self.source)[key]

    def test_only_real_work_by_people_who_are_here_counts(self):
        self.did("dana", "introduced", "limits.py", 1)
        self.did("omer", "cleaned_up", "limits.py", 2)
        self.did("amir", "introduced", "sharing.py", 3)
        self.assertEqual(self.look("files_only_one_person_here_understands"),
                         {"Dana": ["cart-api/limits.py"]})
        self.assertEqual(self.look("files_nobody_here_understands"), ["cart-api/sharing.py"])

    def test_a_long_list_is_cut_to_the_files_that_change_most(self):
        files = [f"part{number}.py" for number in range(MOST_FILES + 5)]
        self.db.executemany("INSERT INTO files_today VALUES ('cart-api', ?)", [(file,) for file in files])
        for number, file in enumerate(files):
            self.did("dana", "introduced", file, number)
        self.did("dana", "extended", files[-1], 100)
        whole = company_overview(self.db, self.source)
        short = most_important(self.db, whole)
        listed = short["files_only_one_person_here_understands"]["Dana"]
        self.assertEqual((len(listed), listed[0]), (MOST_FILES, f"cart-api/{files[-1]}"))
        self.assertEqual(len(whole["files_only_one_person_here_understands"]["Dana"]), MOST_FILES + 5)
        self.assertEqual(short["files_nobody_here_understands"], [])  # nobody changed them in what Lore has
        self.assertTrue(any("5 more" in note for note in short["not_known"]))
        self.assertTrue(any("cannot say" in note for note in short["not_known"]))

    def test_access_of_someone_who_left_or_is_unknown(self):
        self.write(access={"admin": ["dana", "amir", "robot"]})
        self.assertEqual([(a["person"], a["why"]) for a in self.look("access_of_people_who_left")],
                         [("Amir", "no longer works here"), ("robot", "not in the HR system")])

    def test_outdated_documents(self):
        def document(title, text):
            return {"title": title, "last_updated": "2025-01-01", "text": text}
        self.write(tickets=[{"team": "Loyalty"}, {"team": "Checkout"}], documents=[
            document("old store", "cart-api keeps carts in memcached."),
            document("old team", "Ask the Loyalty team."),
            document("new store", "cart-api keeps carts in redis."),
            document("other service", "search-api uses memcached."),
            document("not a team", "Points bring loyalty. Ask the Checkout team."),
        ])
        self.assertEqual([d["title"] for d in self.look("documents_that_are_out_of_date")],
                         ["old store", "old team"])

    def test_a_setting_that_went_back_does_not_make_a_document_old(self):
        self.db.execute("UPDATE setting_changes SET old_value = 'redis', new_value = 'memcached'")
        self.write(documents=[{"title": "d", "last_updated": "2025-01-01",
                               "text": "cart-api keeps carts in redis."}])
        self.assertEqual(self.look("documents_that_are_out_of_date"), [])


if __name__ == "__main__":
    unittest.main()
