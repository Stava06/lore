"""Find migrations by noticing the same setting change in several services."""

import re
from collections import defaultdict

from lore.collect import pr_number, read_json
from lore.repos import git, merged, read_settings


def setting_changes(repo):
    """Yield every setting whose value was changed, from the whole history."""
    for commit in git(repo, "log", "--reverse", "--format=%h", merged(repo)).split():
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only",
                    "--diff-filter=M", "-r", commit).splitlines()
        for file in files:
            if not file.endswith((".yaml", ".yml")):
                continue
            before = read_settings(repo, f"{commit}^", file) or {}
            after = read_settings(repo, commit, file) or {}
            for key in before.keys() & after.keys():
                if before[key] != after[key]:
                    yield commit, (file, key, before[key], after[key])


def is_tuning(*values):
    """Changing a number or turning something on is not a move to something else."""
    return all(re.fullmatch(r"-?[\d.]+|true|false|none", value, re.I) for value in values)


def is_migration(changes):
    """Two services under one ticket, or three services in any case."""
    services = {service for service, _, _ in changes}
    by_ticket = defaultdict(set)
    for service, _, ticket in changes:
        if ticket:
            by_ticket[ticket].add(service)
    return len(services) >= 3 or any(len(found) >= 2 for found in by_ticket.values())


def detect_topics(db, source):
    tickets = {t["id"]: t["title"] for t in read_json(source / "tickets.json")}
    ticket_of = {(pr["service"], pr["number"]): pr["ticket"]
                 for pr in read_json(source / "pull_requests.json")}
    titles = {(service, commit): title for service, commit, title in
              db.execute("SELECT service, hash, title FROM commits")}

    changes = defaultdict(list)
    for repo in sorted((source / "repos").iterdir()):
        for commit, change in setting_changes(repo):
            number = pr_number(titles.get((repo.name, commit), ""))
            changes[change].append((repo.name, commit, ticket_of.get((repo.name, number))))
            db.execute("INSERT INTO setting_changes VALUES (?, ?, ?, ?, ?, ?)",
                       (repo.name, commit, *change))

    for (file, key, old, new), found in changes.items():
        if is_tuning(old, new) or not is_migration(found):
            continue
        used = [ticket for _, _, ticket in found if ticket]
        ticket = max(sorted(set(used)), key=used.count, default=None)
        name = tickets.get(ticket) or f"{key}: {old} -> {new}"
        evidence = ", ".join(f"{service}@{commit}" for service, commit, _ in found)
        db.execute("INSERT INTO topics VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (name, file, key, old, new, ticket, evidence))
    db.commit()
