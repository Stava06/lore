import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import Repo

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "sources"))

import github  # noqa: E402

from lore.classify import classify_all  # noqa: E402
from lore.collect import collect  # noqa: E402
from lore.database import create  # noqa: E402
from lore.detect import detect_topics  # noqa: E402
from lore.ownership import decide_all  # noqa: E402


def user(login, kind="User"):
    return {"__typename": kind, "login": login}


def review(login, state="COMMENTED", body="", comments=(), kind="User"):
    return {"state": state, "body": body, "author": user(login, kind), "comments": {
        "nodes": [{"path": path, "body": text} for path, text in comments]}}


def pull_request(number, title, author, day, commit="", body="", reviews=(), issue=None):
    return {"number": number, "title": title, "body": body, "author": user(author), "commit": commit,
            "mergedAt": f"{day}T10:00:00Z", "mergeCommit": {"oid": commit},
            "reviews": {"nodes": list(reviews)}, "closingIssuesReferences": {"nodes": [issue] if issue else []}}


class CleanTest(unittest.TestCase):
    def test_lines_about_owners_and_template_notes_are_removed(self):
        text = "Make it faster\n<!-- fill\nthis in -->\nCC the code owners: @dana\nDone"
        self.assertEqual(github.clean(text, 100), f"Make it faster\n\n{github.HIDDEN}\nDone")

    def test_long_text_is_cut(self):
        self.assertEqual(github.clean("abcdef", 3), "abc [...]")
        self.assertEqual(github.clean(None, 3), "")

    def test_files_with_the_answer(self):
        for file in ("CODEOWNERS", ".github/CODEOWNERS", "a/OWNERS", "MAINTAINERS.md", ".github/component_owners.yml"):
            self.assertTrue(github.ANSWER_FILE.search(file), file)
        for file in ("src/owners.py/a.c", "src/ownership.py", "docs/downtown.md"):
            self.assertFalse(github.ANSWER_FILE.search(file), file)

    def test_bots_are_not_people(self):
        self.assertTrue(github.is_person(user("robota")))
        for author in (None, user("dependabot", "Bot"), user("ci-bot"), user("bot-merge")):
            self.assertFalse(github.is_person(author))


class AreasTest(unittest.TestCase):
    def test_a_busy_subfolder_is_an_area(self):
        files = {n: ["src/gpu/a.c"] for n in range(4)} | {9: ["src/cpu/b.c", "README.md"]}
        folders = github.split_folders(files)
        self.assertEqual(folders, {"src", "src/gpu"})
        self.assertEqual(github.area_of("src/gpu/deep/x.c", folders), "src/gpu")
        self.assertEqual(github.area_of("src/cpu/b.c", folders), "src")
        self.assertEqual(github.area_of("README.md", folders), "")
        self.assertEqual(github.service_name("src/gpu"), "src-gpu")


class DownloadTest(unittest.TestCase):
    def pages(self):
        for number, more in ((2, True), (1, False)):
            commit = {"oid": f"c{number}", "associatedPullRequests": {"nodes": [
                pull_request(number, "Work", "ann", "2026-01-01", f"c{number}"),
                pull_request(99, "Holds the same commit", "ann", "2026-01-01", "other")]}}
            yield {"rateLimit": {"remaining": 5000}, "repository": {"defaultBranchRef": {"target": {"history": {
                "pageInfo": {"endCursor": f"after {number}", "hasNextPage": more}, "nodes": [commit]}}}}}

    def test_a_stopped_download_continues_and_is_not_repeated(self):
        answers, asked = self.pages(), []

        def ask(after, owner, name):
            asked.append(after)
            if len(asked) == 2:
                raise KeyboardInterrupt
            return next(answers)

        with tempfile.TemporaryDirectory() as folder:
            pages = Path(folder) / "pages"
            with self.assertRaises(KeyboardInterrupt):
                github.download("a", "b", 5, pages, ask)
            for _ in range(2):
                found, seen = github.download("a", "b", 5, pages, ask)
                self.assertEqual([pr["number"] for pr in found], [2, 1])
                self.assertEqual(seen, 2)
        self.assertEqual(asked, [None, "after 2", "after 2"])

    def test_an_update_downloads_only_what_is_new(self):
        def page(numbers, more=False):
            return {"rateLimit": {"remaining": 5000}, "repository": {"defaultBranchRef": {"target": {"history": {
                "pageInfo": {"endCursor": "next", "hasNextPage": more}, "nodes": [
                    {"oid": f"c{n}", "associatedPullRequests": {"nodes": []}} for n in numbers]}}}}}

        def saved():
            return [commit["oid"] for commit in github.saved_commits(downloads)]

        with tempfile.TemporaryDirectory() as folder:
            downloads = Path(folder)
            github.download("a", "b", 5, downloads / "pages", lambda *_: page([2, 1]))
            answers = iter([page([5, 4], more=True), KeyboardInterrupt])

            def stopped(*_):
                if (answer := next(answers)) is KeyboardInterrupt:
                    raise answer
                return answer
            with self.assertRaises(KeyboardInterrupt):
                github.download_new("a", "b", downloads, stopped)
            self.assertEqual(saved(), ["c2", "c1"])  # half an update would leave a hole

            answers = iter([page([5, 4], more=True), page([3, 2], more=True)])
            self.assertEqual(github.download_new("a", "b", downloads, lambda *_: next(answers)), 3)
            self.assertEqual(saved(), ["c5", "c4", "c3", "c2", "c1"])
            self.assertEqual(github.download_new("a", "b", downloads, lambda *_: page([5, 4])), 0)
            self.assertEqual(github.download_new("a", "b", downloads, lambda *_: page([6, 5])), 1)
            self.assertEqual(saved()[:2], ["c6", "c5"])


class ImportTest(unittest.TestCase):
    """A small invented project, from its Git history to what Lore learns."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.into = Path(folder.name) / "out"
        repo = Repo(Path(folder.name) / "project")
        for name in ("gpu", "web", ".github"):
            (repo.path / name).mkdir()
        repo.commit(".github/CODEOWNERS", "/gpu/ @secret-owner\n", "Start")
        repo.commit("gpu/old.c", "int old;\n", "Before the import")
        cls.prs = []

        def merge(files, title, author, **more):
            for file, text in files.items():
                (repo.path / file).write_text(text, encoding="utf-8")
            repo.commit("notes.txt", title, "a title that GitHub shows differently")
            commit = github.git(repo.path, "rev-parse", "HEAD").strip()
            number = len(cls.prs) + 1
            cls.prs.append(pull_request(number, title, author, f"2026-01-0{number}", commit, **more))

        merge({"gpu/fast.c": "int fast;\n", ".github/CODEOWNERS": "/gpu/ @secret-owner @ann\n"},
              "Add a fast path", "ann", body="Faster.\nAdds me to CODEOWNERS.",
              issue={"number": 7, "title": "Slow", "body": "It is slow", "createdAt": "2026-01-01T00:00:00Z",
                     "author": user("stranger")})
        repo.commit("web/direct.js", "1\n", "Pushed without a pull request")
        merge({"gpu/fast.c": "int faster;\n", "web/page.js": "2\n"}, "Use it in the page (#2)", "ben", reviews=[
            review("ann", "APPROVED", "Nice", [("gpu/fast.c", "Please check the empty case here"),
                                               (".github/CODEOWNERS", "Add yourself")]),
            review("ben", body="My own answer"), review("helper", body="I am a robot", kind="Bot")])
        cls.areas, cls.records, cls.people = github.build(repo.path, cls.prs, cls.into)
        cls.lore = cls.into / "lore"
        cls.db = create(":memory:")
        cls.addClassCleanup(cls.db.close)
        collect(cls.db, cls.lore)
        detect_topics(cls.db, cls.lore)
        classify_all(cls.db, cls.lore)
        decide_all(cls.db, cls.lore)

    def record(self, service, number):
        return next(pr for pr in self.records if (pr["service"], pr["number"]) == (service, number))

    def test_a_pull_request_is_recorded_in_every_area_it_changed(self):
        self.assertEqual({(pr["service"], pr["number"]) for pr in self.records},
                         {("gpu", 1), ("gpu", 2), ("web", 2), ("top-level-files", 1), ("top-level-files", 2)})
        self.assertEqual(self.db.execute(
            "SELECT file FROM changed_files WHERE service = 'gpu' AND pr = 2").fetchall(), [("fast.c",)])

    def test_a_comment_on_a_file_belongs_to_its_area(self):
        self.assertEqual([r["comment"] for r in self.record("gpu", 2)["reviews"]],
                         ["Nice", "Please check the empty case here"])
        self.assertEqual([r["comment"] for r in self.record("web", 2)["reviews"]], ["Nice"])

    def test_commits_are_linked_to_people_without_real_emails(self):
        linked = self.db.execute("SELECT person_id, linked_by, email FROM commits WHERE title LIKE '%(#1)' "
                                 "AND service = 'gpu'").fetchall()
        self.assertEqual(linked, [("ann", "hr_email", "ann@users.noreply.github.com")])

    def test_direct_pushes_belong_to_nobody(self):
        self.assertEqual(self.db.execute(
            "SELECT title, person_id FROM commits WHERE service = 'web' ORDER BY rowid").fetchall(),
            [(github.OUTSIDE, None), ("Use it in the page (#2)", "ben")])

    def test_the_first_commit_of_a_project_has_nothing_before_it(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Repo(Path(folder) / "new")
            repo.commit("a.c", "1\n")
            first = github.git(repo.path, "rev-parse", "HEAD").strip()
            github.build(repo.path, [pull_request(1, "Start", "ann", "2026-01-01", first)], Path(folder) / "out")
            repo.commit("a.c", "2\n")
            self.assertEqual(github.before(repo.path, "HEAD"), "HEAD^")

    def test_nobody_is_said_to_have_left(self):
        self.assertEqual({person["id"] for person in self.people}, {"ann", "ben"})
        self.assertTrue(all(person["active"] for person in self.people))

    def test_the_answer_key_does_not_reach_lore(self):
        for file in self.lore.glob("*.json"):
            text = file.read_text(encoding="utf-8")
            self.assertNotIn("secret-owner", text)
            self.assertNotIn("CODEOWNERS", text)
        for repo in (self.lore / "repos").iterdir():
            objects = github.git(repo, "cat-file", "--batch", "--batch-all-objects")
            self.assertNotIn("secret-owner", objects)
            self.assertNotIn("CODEOWNERS", objects)

    def test_the_issue_is_kept_without_the_name_of_a_stranger(self):
        ticket, = json.loads((self.lore / "tickets.json").read_text(encoding="utf-8"))
        self.assertEqual((ticket["id"], ticket["requested_by"]), ("issue-7", None))
        self.assertEqual(self.record("gpu", 1)["ticket"], "issue-7")

    def test_lore_names_a_person_as_a_team_of_one(self):
        team, status = self.db.execute("SELECT team, status FROM ownership WHERE service = 'gpu'").fetchone()
        self.assertEqual((team, status), ("ann", "needs_manager"))


if __name__ == "__main__":
    unittest.main()
