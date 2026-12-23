import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from lore.state import check_service, load_topics

TOPICS = Path(__file__).parent.parent / "topics.yaml"


class StateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name) / "example-api"
        self.repo.mkdir()
        self.git("init", "--quiet")
        self.topic = load_topics(TOPICS)[0]

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@acme.example", *args],
            cwd=self.repo, check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull})

    def commit(self, filename, text):
        (self.repo / filename).write_text(text, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "change")

    def result(self):
        return check_service(self.repo, self.topic)[0]

    def test_follows_the_latest_commit(self):
        self.commit("config.yaml", "auth: legacy-auth\n")
        self.assertEqual(self.result(), "not_moved")
        self.commit("config.yaml", "auth: keycloak\n")
        self.assertEqual(self.result(), "moved")

    def test_anything_unexpected_is_unknown(self):
        self.commit("README.md", "no config here\n")
        self.assertEqual(self.result(), "unknown")
        for text in ["auth: something-else\n", "port: 80\n", "", "auth: [broken\n"]:
            self.commit("config.yaml", text)
            self.assertEqual(self.result(), "unknown", text)

    def test_a_new_topic_needs_no_code_change(self):
        self.topic = {"id": "tracing", "file": "settings.yaml", "key": "tracing",
                      "values": {True: "enabled", False: "disabled"}}
        self.commit("settings.yaml", "tracing: true\n")
        self.assertEqual(self.result(), "enabled")

    def test_missing_repository_is_unknown(self):
        self.assertEqual(check_service(self.repo / "missing", self.topic), ("unknown", None))


if __name__ == "__main__":
    unittest.main()
