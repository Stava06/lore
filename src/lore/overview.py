"""Look at the whole company at once and list what needs attention."""

import re
from collections import Counter, defaultdict

from lore.collect import read_json
from lore.ownership import EVIDENCE, active_teams
from lore.personal import without_a_person

# Settings and documentation do not show that someone understands a feature.
NOT_CODE = (".yaml", ".yml", ".json", ".toml", ".md", ".txt", ".lock")
MOST_FILES = 20  # in an answer for an assistant
UNDERSTANDS = ("Someone understands a file if they built, extended or fixed it, "
               "designed it, or gave a technical comment when reviewing it.")


def without_a_valid_team(db):
    teams = active_teams(db)
    return [
        {"service": service, "record_says": registered, "responsible_today": team, "status": status}
        for service, registered, team, status in db.execute("""
            SELECT id, registered_owner, team, status FROM services
            JOIN ownership ON ownership.service = services.id ORDER BY id
        """) if registered not in teams]


def left_with_access(db, source):
    people = {who: (name, active) for who, name, active in
              db.execute("SELECT id, name, active FROM people")}
    return [{"person": people.get(who, (who, 0))[0], "access": role,
             "why": "no longer works here" if who in people else "not in the HR system"}
            for role, ids in sorted(read_json(source / "access.json").items())
            for who in ids if not people.get(who, (who, 0))[1]]


def understood_by(db):
    """{(service, file): names of people here today who understand it}"""
    found = {}
    for service, file in db.execute("SELECT service, file FROM files_today"):
        if not file.endswith(NOT_CODE):
            found[service, file] = set()
    for service, file, name, kind in db.execute("""
        SELECT changed_files.service, file, name, kind FROM changed_files
        JOIN involvement ON involvement.service = changed_files.service
                        AND involvement.pr = changed_files.pr
        JOIN people ON people.id = involvement.person_id
        WHERE active = 1
    """):
        if kind in EVIDENCE and (service, file) in found:
            found[service, file].add(name)
    return found


def knowledge_at_risk(db):
    """Return ({person: files only they understand}, files nobody understands)."""
    alone, nobody = defaultdict(list), []
    for (service, file), names in sorted(understood_by(db).items()):
        if len(names) == 1:
            alone[next(iter(names))].append(f"{service}/{file}")
        elif not names:
            nobody.append(f"{service}/{file}")
    return dict(sorted(alone.items())), nobody


def says(text, words):
    return re.search(rf"(?<![\w-]){re.escape(words)}(?![\w-])", text, re.I) is not None


def outdated_documents(db, source):
    """Documents that mention a replaced setting, or a team that no longer exists."""
    changes = db.execute("SELECT service, file, key, old_value FROM setting_changes").fetchall()
    teams = active_teams(db)
    tickets = {ticket["team"] for ticket in read_json(source / "tickets.json")}
    closed = tickets - teams
    today = {tuple(where): value for *where, value in
             db.execute("SELECT service, file, key, value FROM settings_today")}

    found = []
    for document in read_json(source / "documents.json"):
        text, reasons = document["text"], set()
        for service, file, key, old in changes:
            # Numbers and "true" appear in documents for many other reasons.
            if not re.fullmatch(r"[A-Za-z][\w-]{3,}", old) or old.lower() == "false":
                continue
            if says(text, service) and says(text, old):
                now = today.get((service, file, key))
                if now and now != old:
                    reasons.add(f"it mentions {old}, but {service} now uses {now}")
        for team in closed:
            if says(text, f"{team} team") or says(text, f"team {team}"):
                reasons.add(f"it mentions the {team} team, which no longer exists")
        if reasons:
            found.append({"title": document["title"], "last_updated": document["last_updated"],
                          "why": sorted(reasons)})
    return found


def most_important(db, overview):
    """The same overview, short enough for an assistant to read: the files that change most come first.

    A real project has thousands of files. A list of all of them hides what matters.
    """
    changes = Counter(f"{service}/{file}" for service, file in db.execute("SELECT service, file FROM changed_files"))
    alone = {file: person for person, files in overview["files_only_one_person_here_understands"].items() for file in files}
    nobody = overview["files_nobody_here_understands"]
    seen = [file for file in nobody if changes[file]]

    def first(files):
        return sorted(files, key=lambda file: (-changes[file], file))[:MOST_FILES]
    people = defaultdict(list)
    for file in first(alone):
        people[alone[file]].append(file)
    notes = [f"Only the {MOST_FILES} files that change most are listed. {len(files) - MOST_FILES} more are {what}."
             for files, what in ((alone, "understood by one person"), (seen, "understood by nobody here"))
             if len(files) > MOST_FILES]
    if len(nobody) > len(seen):
        notes.append(f"{len(nobody) - len(seen)} files did not change in any pull request that Lore has, "
                     "so Lore cannot say who understands them.")
    return {**overview, "files_only_one_person_here_understands": dict(sorted(people.items())),
            "files_nobody_here_understands": first(seen), "not_known": overview["not_known"] + notes}


def company_overview(db, source):
    alone, nobody = knowledge_at_risk(db)
    unclear = db.execute("SELECT COUNT(*) FROM involvement WHERE kind = 'unclear'").fetchone()[0]
    return {
        "services_without_a_valid_team_on_record": without_a_valid_team(db),
        "services_that_need_a_new_person": without_a_person(db),
        "access_of_people_who_left": left_with_access(db, source),
        "files_only_one_person_here_understands": alone,
        "files_nobody_here_understands": nobody,
        "how_understanding_is_decided": UNDERSTANDS,
        "documents_that_are_out_of_date": outdated_documents(db, source),
        "not_known": [
            "Understanding is based on pull requests. People may know more than they show.",
            "A document can be wrong in ways that Lore does not check.",
            *([f"Unclear cases that are not counted: {unclear}."]
              if unclear else []),
        ],
    }
