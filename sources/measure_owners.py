"""Compare the people that Lore names with the owners that a GitHub project lists itself.

    uv run python sources/measure_owners.py build-github
    uv run python sources/measure_owners.py build-github --without-model   # only the rules, in seconds

The project's CODEOWNERS file is the answer key. Lore never read it: sources/github.py hides it.
The rules of the comparison are in docs/open-source.md. They were written before the first result.

Only counts are printed. The names stay in owners*.json, inside the ignored folder.
"""

import argparse
import json
import math
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

from lore import pipeline
from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.ownership import decide_all
from lore.personal import knows
from lore.state import remember_today

FEWEST = 3  # pull requests in an area, or there is too little to learn from
PLACES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


# --- Reading the project ---


def keep_answers(source):
    """An interrupted run leaves a draft. Its model answers are kept, so the next run continues."""
    draft, path = source / "lore.db.next", source / "lore.db"
    with pipeline.only_one_writer(source):
        if draft.exists() and not path.exists():
            db = sqlite3.connect(draft)
            db.execute("SELECT COUNT(*) FROM sqlite_master")  # undo a half-written change
            db.close()
            draft.replace(path)


def read(source):
    """Let Lore read everything, but not search for the reasons behind changes.

    That search needs hours in a big project, and it does not influence who is named.
    """
    keep_answers(source)
    pipeline.fill_gaps = lambda *_, **__: True
    print("Lore is reading the project. With the local model this can take hours.", flush=True)
    db, model_ready = pipeline.prepare(source)
    if not model_ready:
        sys.exit("The local model stopped answering. Run the same command again to continue.")
    if pipeline.answers_to_come(source / "lore.db"):
        sys.exit("Some answers of the model are still missing, so this would not be a fair comparison.")
    return db


def read_without_model(source):
    """What the rules can decide alone. Unclear cases stay unclear, and are not counted."""
    db = create(":memory:")
    collect(db, source)
    detect_topics(db, source)
    remember_today(db, source / "repos")
    classify_all(db, source)
    decide_all(db, source)
    return db


# --- The answer key ---


def to_regex(pattern):
    """CODEOWNERS patterns look like .gitignore, but "folder/*" does not reach into subfolders."""
    anchored = "/" in pattern.rstrip("/")
    body = pattern.strip("/")
    text = "".join({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
                   for part in re.findall(r"\*\*/|\*\*|\*|\?|[^*?]+", body))
    end = "/.+" if pattern.endswith("/") else "" if pattern.endswith("/*") else "(?:/.*)?"
    return re.compile(("" if anchored else "(?:.*/)?") + text + end)


def read_key(text):
    """Return [(pattern, owners)]. Owners is None when a team's members are not written in the file."""
    # Some projects write the members in a comment: "# org/team : ann, bob"
    teams = {team.lower(): {name.lower() for name in re.findall(r"[\w-]+", names)}
             for team, names in re.findall(r"^#\s*@?([\w.-]+/[\w.-]+)\s*:(.*)$", text, re.M)}
    rules = []
    for line in text.splitlines():
        words = line.split("#")[0].split()
        if not words:
            continue
        owners = set()
        for word in words[1:]:
            name = word.lstrip("@").lower()
            members = teams.get(name) if "/" in name else {name}
            if members is None:
                owners = None
                break
            owners |= members
        rules.append((to_regex(words[0]), None if owners is None else frozenset(owners)))
    return rules


def owners_of(file, rules):
    """The last matching line wins, as on GitHub."""
    return next((owners for pattern, owners in reversed(rules) if pattern.fullmatch(file)), None)


def listed_owners(files, rules):
    """The owners of more than half of the files in an area, or None when there is no single answer."""
    if not files:
        return None
    owners, count = Counter(owners_of(file, rules) for file in files).most_common(1)[0]
    return owners if owners and count * 2 > len(files) else None


def find_key(into):
    """CODEOWNERS as it was in the newest imported commit."""
    newest = (into / "newest.txt").read_text(encoding="utf-8")
    for place in PLACES:
        found = subprocess.run(["git", "show", f"{newest}:{place}"],
                               cwd=into / "download" / "history.git", capture_output=True, text=True)
        if found.returncode == 0:
            return found.stdout
    sys.exit("This project has no CODEOWNERS file, so there is nothing to compare with.")


# --- Who is named ---


def ranked(rows):
    """Most often first. Equal counts are ordered by name, as Lore does."""
    return [who for who, _ in sorted(Counter(rows).items(), key=lambda pair: (-pair[1], pair[0]))]


def names_for(db, service):
    """{method: people, best first}. All methods see the same imported pull requests."""
    def people(where="", *values):
        return ranked(who for who, in db.execute(
            f"SELECT person_id FROM involvement WHERE {where or '1'}", values))
    return {
        "Lore": knows(db, service),
        "most pull requests": people("service = ? AND part = 'author'", service),
        "took part most often": people("service = ?", service),
        "most active in the project": people(),
    }


def measure(db, folders, rules):
    """One row for each area that has an answer."""
    rows = []
    for service, folder in sorted(folders.items()):
        prefix = f"{folder}/" if folder else ""
        files = [prefix + file for file, in db.execute(
            "SELECT file FROM files_today WHERE service = ?", (service,))]
        owners = listed_owners(files, rules)
        count, = db.execute("SELECT COUNT(*) FROM pull_requests WHERE service = ?", (service,)).fetchone()
        if owners and count >= FEWEST:
            team, status = db.execute("SELECT team, status FROM ownership WHERE service = ?",
                                      (service,)).fetchone()
            rows.append({"service": service, "pull_requests": count, "owners": sorted(owners),
                         "named": names_for(db, service), "decided": team if status == "decided" else None})
    return rows


# --- The comparison ---


def is_right(row, method, first):
    return any(who.lower() in row["owners"] for who in row["named"][method][:first])


def sign_test(wins, losses):
    """How often chance alone gives a difference at least this big."""
    total = wins + losses
    tail = sum(math.comb(total, k) for k in range(max(wins, losses), total + 1)) / 2 ** total
    return min(1.0, 2 * tail)


def summary(rows):
    lore_first = [is_right(row, "Lore", 1) for row in rows]
    methods = {}
    for method in rows[0]["named"]:
        first = [is_right(row, method, 1) for row in rows]
        wins = sum(a and not b for a, b in zip(lore_first, first))
        losses = sum(b and not a for a, b in zip(lore_first, first))
        methods[method] = {
            "first name is an owner": sum(first),
            "an owner in the first three": sum(is_right(row, method, 3) for row in rows),
            "an owner anywhere in the list": sum(is_right(row, method, None) for row in rows),
            "names in the list, on average": round(sum(len(r["named"][method]) for r in rows) / len(rows), 1),
            "nobody named": sum(not row["named"][method] for row in rows),
            "only Lore is right": wins, "only this one is right": losses,
            "chance": round(sign_test(wins, losses), 3),
        }
    decided = [row for row in rows if row["decided"]]
    right = sum(row["decided"].lower() in row["owners"] for row in decided)
    return {"areas measured": len(rows), "methods": methods, "one responsible person": {
        "right": right, "wrong": len(decided) - right, "not known": len(rows) - len(decided)}}


def main():
    parser = argparse.ArgumentParser(description="Compare Lore with a project's own list of owners.")
    parser.add_argument("into", type=Path, nargs="?", default=Path("build-github"))
    parser.add_argument("--without-model", action="store_true", help="use only the rules")
    args = parser.parse_args()
    into = args.into

    db = (read_without_model if args.without_model else read)(into / "lore")
    folders = json.loads((into / "areas.json").read_text(encoding="utf-8"))
    rows = measure(db, folders, read_key(find_key(into)))
    if not rows:
        sys.exit("No area has both a clear owner and enough pull requests.")
    result = {"areas imported": len(folders), **summary(rows)}
    name = "owners-without-model.json" if args.without_model else "owners.json"
    (into / name).write_text(json.dumps({"summary": result, "areas": rows}, indent=2) + "\n",
                             encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
