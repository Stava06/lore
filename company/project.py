"""Show Lore on a real project from GitHub, beside the invented company.

chat.py serves this at /project. The importer is sources/github.py, and it only reads from GitHub.
Everything stays in build-github/ on this computer, which is not in Git.

Nothing here needs the local model. Rules decide the clear cases, and what the model has not read
is shown only as "changed it" or "commented on it", never as understanding.
"""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from lore.collect import read_json
from lore.overview import NOT_CODE
from lore.pipeline import last_update, prepare

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "build-github"
IMPORTER = ROOT / "sources" / "github.py"
NAME = re.compile(r"[A-Za-z0-9][\w.-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
SUGGESTED = "ggml-org/llama.cpp"
SIZES = (50, 100, 250, 500)  # pull requests
AREAS = 9        # on the map
NEAREST = 2      # people for each area on the map
MOST_SHOWN = 6   # items in one list
TOP = "Files at the top"

# What someone did in one pull request, best evidence first.
DID = {"introduced": "built a part of it", "designed": "shaped its design", "fixed": "fixed it",
       "extended": "added to it", "reviewed": "reviewed it in depth",
       "changed": "changed it", "commented": "commented on a change"}


def folder_of(name, root=None):
    return (root or FOLDER) / name.replace("/", "__")


def imported(root=None):
    """Names of the projects that are ready to show."""
    root = root or FOLDER
    return sorted(folder.name.replace("__", "/", 1) for folder in (root.iterdir() if root.is_dir() else [])
                  if last_update(folder / "lore" / "lore.db"))


def took_part(db):
    """{area: {person: {what they did: pull requests}}}. Approving and cleaning up do not count."""
    found = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for area, who, kind, part, number in db.execute("""
        SELECT service, name, kind, part, pr FROM involvement JOIN people ON people.id = person_id
        WHERE kind NOT IN ('approved_only', 'cleaned_up')
    """):
        if kind == "unclear":
            kind = "changed" if part == "author" else "commented"
        found[area][who][kind].add(number)
    return found


def in_order(people):
    """The most pull requests first. Equal people are ordered by name."""
    return sorted(people, key=lambda who: (-len(set().union(*people[who].values())), who.lower()))


def describe(did):
    """What one person did in one area, with the pull requests."""
    return {"did": [f"{DID[kind]} ({len(did[kind])} pull request{'s' if len(did[kind]) > 1 else ''})"
                    for kind in DID if kind in did],
            "proof": sorted(set().union(*did.values()), reverse=True)[:MOST_SHOWN]}


def places(source):
    """{area: its folder}, for example ggml-src-ggml-cuda: ggml/src/ggml-cuda"""
    return {service["id"]: TOP if service["does"] == "The files at the top"
            else service["does"].removeprefix("The files in ").rstrip("/")
            for service in read_json(source / "services.json")}


def path_of(folder, file):
    return file if folder == TOP else f"{folder}/{file}"


def project_map(db, source):
    folders, everyone = places(source), took_part(db)
    size = defaultdict(int, db.execute("SELECT service, COUNT(*) FROM pull_requests GROUP BY service"))
    shown = sorted((area for area in folders if everyone.get(area)), key=lambda a: (-size[a], a))[:AREAS]
    links = [{"person": who, "area": area, "count": len(set().union(*everyone[area][who].values()))}
             for area in shown for who in in_order(everyone[area])[:NEAREST]]
    people = sorted({link["person"] for link in links},
                    key=lambda who: min(i for i, link in enumerate(links) if link["person"] == who))
    first, last, count = db.execute(
        "SELECT MIN(date), MAX(date), COUNT(DISTINCT number) FROM pull_requests").fetchone()
    unread, cases = db.execute("SELECT SUM(kind = 'unclear'), COUNT(*) FROM involvement").fetchone()
    return {"people": people, "links": links, "from": first, "to": last, "count": count,
            "areas": [{"id": area, "folder": folders[area], "changes": size[area]} for area in shown],
            "all_areas": sorted(folders.values()), "unread": unread or 0, "cases": cases,
            "contributors": len({who for area in everyone.values() for who in area})}


def without(db, source, who):
    """What this project would miss if one person were not available. Nothing is changed or claimed about them."""
    folders, everyone = places(source), took_part(db)
    alone, covered = [], []
    for area, people in everyone.items():
        if who not in people:
            continue
        others = [name for name in in_order(people) if name != who]
        (covered if others else alone).append({"folder": folders[area], "next": others[:3], **describe(people[who])})
    covered.sort(key=lambda item: -len(item["proof"]))

    touched = defaultdict(set)
    for area, file, name, kind in db.execute("""
        SELECT changed_files.service, file, name, kind FROM changed_files
        JOIN involvement ON involvement.service = changed_files.service AND involvement.pr = changed_files.pr
        JOIN people ON people.id = person_id
        JOIN files_today USING (service, file)
    """):
        if kind not in ("approved_only", "cleaned_up") and not file.endswith(NOT_CODE):
            touched[path_of(folders[area], file)].add(name)
    files = sorted(file for file, names in touched.items() if names == {who})
    return {"person": who, "alone": alone, "covered": covered[:MOST_SHOWN], "more": max(0, len(covered) - MOST_SHOWN),
            "files": files[:MOST_SHOWN], "all_files": len(files)}


def who_can_help(db, source, words):
    """The people to ask about a folder or a file, found by its name."""
    words = words.strip().strip("/").lower()
    folders, everyone = places(source), took_part(db)
    if not words:
        return {"title": "Write a folder or a file name", "people": []}
    area = next((a for a, folder in folders.items() if folder.lower() == words), None) or next(
        (a for a, folder in sorted(folders.items(), key=lambda item: len(item[1])) if words in folder.lower()), None)
    if area:
        people = everyone.get(area, {})
        return {"title": folders[area], "people": [
            {"name": who, **describe(people[who])} for who in in_order(people)[:3]]}

    files = [(a, file) for a, file in db.execute("SELECT service, file FROM files_today ORDER BY LENGTH(file), file")
             if words in path_of(folders[a], file).lower()]
    for where, file in files:  # the shortest name that someone changed
        numbers = {n for n, in db.execute("SELECT pr FROM changed_files WHERE service = ? AND file = ?", (where, file))}
        people = {who: kept for who, did in everyone.get(where, {}).items()
                  if (kept := {kind: prs & numbers for kind, prs in did.items() if prs & numbers})}
        if people:
            return {"title": path_of(folders[where], file), "people": [
                {"name": who, **describe(people[who])} for who in in_order(people)[:3]]}
    if files:
        return {"title": path_of(folders[files[0][0]], files[0][1]), "people": [],
                "text": "Nobody changed it in the imported pull requests, so Lore does not know."}
    return {"title": "I found no such folder or file", "people": []}


class Projects:
    """The imported projects, and at most one import at a time."""

    def __init__(self, root=None):
        self.root = root or FOLDER
        self.lock = threading.Lock()
        self.busy = self.line = self.problem = None

    def state(self):
        return {"ready": imported(self.root), "busy": self.busy, "line": self.line, "problem": self.problem,
                "suggested": SUGGESTED, "sizes": SIZES}

    def start(self, name, count):
        """Begin to import a project. Return what is wrong with the request, or None."""
        if not NAME.fullmatch(name):
            return "Write the project as owner/name, for example " + SUGGESTED
        if count not in SIZES:
            return "Choose one of the sizes."
        if not shutil.which("gh"):
            return "Install the GitHub program gh from cli.github.com, and run: gh auth login"
        with self.lock:
            if self.busy:
                return f"{self.busy} is still being read."
            self.busy, self.line, self.problem = name, "Asking GitHub", None
        threading.Thread(target=self.read, args=(name, count), daemon=True).start()
        return None

    def read(self, name, count):
        try:
            into = folder_of(name, self.root)
            with subprocess.Popen([sys.executable, "-u", str(IMPORTER), name, "--prs", str(count), "--into", str(into)],
                                  cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as run:
                for line in run.stdout:
                    if line.strip():
                        self.line = line.strip()
            if run.returncode:
                raise OSError(self.line)
            self.line = "Working out who did what"
            prepare(into / "lore", with_model=False)[0].close()
        except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as problem:
            self.problem = f"{name} could not be read. {problem}"
        finally:
            self.busy = self.line = None

    def ask(self, name, what, *more):
        """Run one of the functions above on an imported project, or return None."""
        if name not in imported(self.root):
            return None
        source = folder_of(name, self.root) / "lore"
        with closing(sqlite3.connect(source / "lore.db")) as db:
            return what(db, source, *more)
