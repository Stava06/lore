"""Say who to ask about some files: people who worked on them or near them, and lately.

Counting changes is not enough. Someone who fixed this file last week can help more than someone
who made ten changes elsewhere in the service last year. So every earlier change gives points:

    points = what the person did  x  how close the change was  x  how long ago it was

This needs no model. The numbers were chosen on one part of a real project, and tested on another
part that was not used to choose them. See docs/who-to-ask.md.
"""

from collections import defaultdict
from datetime import date
from functools import lru_cache
from typing import NamedTuple

WROTE, COMMENTED, APPROVED = "wrote", "commented", "approved"
POINTS = {WROTE: 1.0, COMMENTED: 1.5, APPROVED: 1.0}
SAME_FILE, SAME_FOLDER, SAME_SERVICE, ELSEWHERE = 1.0, 0.3, 0.1, 0.003
HALF_LIFE = 30  # days until a change counts half
CLEAR = 2       # the first person has at least this many times the points of the second


class Change(NamedTuple):
    """One merged pull request."""
    name: str
    day: int       # a day number, so that two days can be subtracted
    files: frozenset
    did: dict      # {person: WROTE, COMMENTED or APPROVED}


def folder_of(file):
    return file.rpartition("/")[0]


def first_folder(file):
    """In Lore every file name starts with its service."""
    return file.partition("/")[0]


@lru_cache(maxsize=10_000)
def places(files, service_of):
    """The folders and services of some files. The same old change is looked at for every question."""
    return {folder_of(file) for file in files}, {service_of(file) for file in files}


def closeness(asked, change, service_of=first_folder):
    """Between 0 and 1: how close a change was to the files in the question, on average."""
    folders, services = places(change.files, service_of)
    return sum(SAME_FILE if file in change.files else
               SAME_FOLDER if folder_of(file) in folders else
               SAME_SERVICE if service_of(file) in services else
               ELSEWHERE for file in asked) / len(asked)


def rank(asked, changes, service_of=first_folder):
    """Return [(person, points, [(points, change)])], best first. The same points are ordered by name."""
    newest = max((change.day for change in changes), default=0)
    found = defaultdict(list)
    for change in changes:
        worth = closeness(asked, change, service_of) * 0.5 ** ((newest - change.day) / HALF_LIFE)
        for person, part in change.did.items():
            found[person].append((POINTS[part] * worth, change))
    points = {person: sum(worth for worth, _ in gave) for person, gave in found.items()}
    return [(person, points[person], sorted(found[person], key=lambda gave: (-gave[0], gave[1].name)))
            for person in sorted(points, key=lambda person: (-points[person], person))]


def is_clear(ranked):
    """Is the first person far ahead of the second?"""
    return len(ranked) == 1 or len(ranked) > 1 and ranked[0][1] >= CLEAR * ranked[1][1]


# --- From Lore's database ---


def part_of(part, kind):
    """What counts here, or None. Removing old code does not show that someone knows it."""
    if part == "author":
        return None if kind == "cleaned_up" else WROTE
    return APPROVED if kind == "approved_only" else COMMENTED


def all_changes(db):
    """Every pull request that changed files, with what each person did in it."""
    files, did = defaultdict(set), defaultdict(dict)
    for service, number, file in db.execute("SELECT service, pr, file FROM changed_files"):
        files[service, number].add(f"{service}/{file}")
    for service, number, who, part, kind in db.execute("SELECT service, pr, person_id, part, kind FROM involvement"):
        if what := part_of(part, kind):
            did[service, number][who] = what
    return [Change(f"{service}#{number}", date.fromisoformat(day[:10]).toordinal(),
                   frozenset(files[service, number]), did[service, number])
            for service, number, day in db.execute("SELECT service, number, date FROM pull_requests ORDER BY date")
            if day and files[service, number]]


def find_files(db, asked):
    """Return (files, not found). A name may leave out the service, or the first folders. A service means all its files."""
    known = {f"{service}/{file}" for table in ("files_today", "changed_files")
             for service, file in db.execute(f"SELECT DISTINCT service, file FROM {table}")}
    services = {service for service, in db.execute("SELECT id FROM services")}
    files, unknown = set(), []
    for name in asked:
        name = name.strip().removeprefix("./").strip("/")
        found = {file for file in known if name and (file == name or file.endswith(f"/{name}"))}
        if name in services:
            found = {file for file in known if first_folder(file) == name}
        elif not found and "/" in name and first_folder(name) in services:
            found = {name}  # a new file: whoever worked near it can still help
        files |= found
        if not found:
            unknown.append(name)
    return files, unknown
