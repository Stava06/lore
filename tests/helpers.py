import os
import subprocess


class Repo:
    """A small temporary Git repository."""

    def __init__(self, path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "--quiet")

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@acme.example", *args],
            cwd=self.path, check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull})

    def commit(self, file, text, message="change"):
        (self.path / file).write_text(text, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", message)
