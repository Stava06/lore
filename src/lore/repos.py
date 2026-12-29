import json
import os
import re
import subprocess
import threading
from contextlib import contextmanager

import yaml

# A commit never changes, so what Git says about one can be remembered.
ONE_COMMIT = re.compile(r"[0-9a-f]{7,40}\^?(:.+)?")
_memory = threading.local()  # the background update has its own


@contextmanager
def remember_commits(db):
    """Keep what Git says about each commit, so that only new commits are read again."""
    _memory.db = db
    try:
        yield
    finally:
        _memory.db = None


def git(repo, *args):
    """Return the output, or None when Git cannot answer."""
    if not repo.is_dir():
        return None
    key, memory = None, getattr(_memory, "db", None)
    if memory and any(ONE_COMMIT.fullmatch(arg) for arg in args):
        key = (repo.name, json.dumps(args))
        saved = memory.execute(
            "SELECT output FROM git_answers WHERE repo = ? AND args = ?", key).fetchone()
        if saved:
            return saved[0]
    # Without the ceiling, a folder that lost its history would get answers from the project around it.
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                            env={**os.environ, "GIT_CEILING_DIRECTORIES": str(repo.resolve().parent)})
    found_nothing = args[0] == "grep" and result.returncode == 1 and not result.stderr
    if result.returncode != 0 and not found_nothing:
        return None
    if key:
        memory.execute("INSERT INTO git_answers VALUES (?, ?, ?)", (*key, result.stdout))
    return result.stdout


def merged(repo):
    """Return the newest commit on main. Work on other branches is not true yet."""
    for branch in ("refs/heads/main", "HEAD"):
        commit = git(repo, "rev-parse", "--verify", "--quiet", branch)
        if commit:
            return commit.strip()
    return None


def files_of(repo):
    return git(repo, "ls-tree", "-r", "--name-only", merged(repo) or "HEAD") or ""


def read_settings(repo, commit, file):
    """Return the simple top-level settings of a YAML file, or None if unreadable."""
    text = git(repo, "show", f"{commit}:{file}")
    if text is None:
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    return {str(key): str(value) for key, value in data.items()
            if isinstance(value, (str, int, float, bool))}
