import tempfile
import unittest
from pathlib import Path

from helpers import Repo
from lore.state import check_service

RULE = ("config.yaml", "auth", "legacy-auth", "keycloak")


class StateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Repo(Path(folder.name) / "example-api")

    def result(self):
        return check_service(self.repo.path, *RULE)[0]

    def test_follows_the_latest_commit(self):
        self.repo.commit("config.yaml", "auth: legacy-auth\n")
        self.assertEqual(self.result(), "not_moved")
        self.repo.commit("config.yaml", "auth: keycloak\n")
        self.assertEqual(self.result(), "moved")

    def test_anything_unexpected_is_unknown(self):
        self.repo.commit("README.md", "no config here\n")
        self.assertEqual(self.result(), "unknown")
        for text in ["auth: something-else\n", "port: 80\n", "", "auth: [broken\n"]:
            self.repo.commit("config.yaml", text)
            self.assertEqual(self.result(), "unknown", text)

    def test_missing_repository_is_unknown(self):
        self.assertEqual(check_service(self.repo.path / "missing", *RULE), ("unknown", None))


if __name__ == "__main__":
    unittest.main()
