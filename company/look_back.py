"""Go back in time in the project on the screen: whom would Lore have named, and who really answered?

For every pull request Lore gets only what was merged before it. The same is done with the Git
history alone, which shows who wrote the code but not who reviewed it.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "sources"))
import measure_who_to_ask as measure

from lore.suggest import WROTE, Change, all_changes, first_folder, rank

LEAST_BEFORE = 20  # pull requests to learn from first
SHOWN = 12         # the newest ones, to look at one by one
FILES = 4
WHAT = {"introduced": "built", "extended": "added to", "fixed": "fixed", "designed": "shaped a change to",
        "reviewed": "reviewed a change to", "approved_only": "approved a change to", "unclear": "worked on",
        "cleaned_up": "cleaned up"}


def whole_changes(db):
    """An import splits a pull request between its folders. Here it is one change again."""
    found = {}
    for part in all_changes(db):
        number = part.name.split("#")[1]
        old = found.get(number)
        did = {**part.did, **{who: what for who, what in (old.did if old else {}).items() if what != "approved"}}
        found[number] = Change(number, part.day, part.files | (old.files if old else frozenset()), did)
    return list(found.values())


def why(db, person, gave, files):
    """The strongest reason to name this person, in a few words."""
    change = gave[0][1]
    services = sorted({first_folder(file) for file in change.files}, key=lambda s: -sum(first_folder(f) == s for f in files))
    kind, title = db.execute(f"""
        SELECT kind, title FROM involvement JOIN pull_requests
            ON pull_requests.service = involvement.service AND number = pr
        WHERE person_id = ? AND number = ? AND involvement.service IN ({", ".join("?" * len(services))})
        ORDER BY kind = 'approved_only', kind = 'unclear'""", (person, int(change.name), *services)).fetchone()
    where = "the same file" if change.files & files else "code near it"
    return f"{WHAT.get(kind, 'worked on')} {where}: \"{title}\""


def look_back(db, source=None):
    """The newest pull requests one by one, and how often each method was right in all of them."""
    changes = whole_changes(db)
    names = dict(db.execute("SELECT id, name FROM people"))
    titles = {str(number): (title, date) for number, title, date in db.execute("SELECT number, title, date FROM pull_requests")}
    shown, total, right = [], 0, {"lore": 0, "git": 0}
    for place in range(LEAST_BEFORE, len(changes)):
        change, before = changes[place], changes[:place]
        author = next((who for who, what in change.did.items() if what == WROTE), None)
        answered = [who for who in change.did if who != author]
        if not answered:
            continue
        lore = [found for found in rank(change.files, before) if found[0] != author][:3]
        git = [who for who in measure.simple_methods(change.files, before, first_folder)["Git history"] if who != author][:3]
        first = {"lore": bool(lore) and lore[0][0] in answered, "git": bool(git) and git[0] in answered}
        total += 1
        for method in right:
            right[method] += first[method]
        title, date = titles[change.name]
        shown.append(lambda change=change, lore=lore, git=git, answered=answered, first=first, title=title, date=date, author=author: {
            "number": change.name, "title": title, "date": date, "by": names.get(author, author),
            "files": sorted(change.files)[:FILES], "more_files": max(0, len(change.files) - FILES),
            "lore": [{"name": names.get(who, who), "why": why(db, who, gave, change.files), "right": who in answered}
                     for who, _, gave in lore],
            "git": [{"name": names.get(who, who), "right": who in answered} for who in git],
            "answered": [names.get(who, who) for who in answered], "first": first})
    return {"changes": [show() for show in shown[-SHOWN:]][::-1], "total": total, **right, "learned_from": len(changes)}
