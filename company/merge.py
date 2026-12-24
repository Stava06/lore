"""Merge one more pull request into the small company, to see Lore notice it.

    uv run lore watch                  # in one terminal
    uv run python company/merge.py     # in another

To go back to the original company: uv run python company/build.py
"""

import json
import subprocess
from pathlib import Path


def merge(source, service, author, email, title, files, branch="main", **fields):
    """Do what a merge does: one commit, and one more pull request."""
    path = source / "pull_requests.json"
    pull_requests = json.loads(path.read_text(encoding="utf-8"))
    number = 1 + sum(pr["service"] == service for pr in pull_requests)
    repo = source / "repos" / service
    run = lambda *args: subprocess.run(  # noqa: E731
        ["git", "-c", f"user.name={author}", "-c", f"user.email={email}", *args],
        cwd=repo, check=True, capture_output=True)
    if branch != "main":
        run("switch", "--create", branch)
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    run("add", ".")
    run("commit", "--message", f"{title} (#{number})")
    if branch == "main":
        pull_requests.append({
            "service": service, "number": number, "date": "2026-12-01", "author": author,
            "title": title, "description": "", "ticket": None, "approved_by": ["ron"],
            "reviews": [{"by": "ron", "comment": "Looks good"}], **fields})
        path.write_text(json.dumps(pull_requests), encoding="utf-8")


if __name__ == "__main__":
    build = Path(__file__).parent.parent / "build"
    merge(build, "billing-api", "omer", "omer@acme.example", "Move billing-api to Keycloak",
          {"config.yaml": "auth: keycloak\n"}, ticket="IDN-4")
    print("Merged: Move billing-api to Keycloak")
