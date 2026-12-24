"""Look at the whole company at once and list what needs attention."""

import re
from collections import defaultdict

from lore.collect import read_json
from lore.ownership import EVIDENCE, active_teams
from lore.repos import git, merged, read_settings

# Settings and documentation do not show that someone understands a feature.
NOT_CODE = (".yaml", ".yml", ".json", ".toml", ".md", ".txt", ".lock")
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


def files_of(repo):
    return git(repo, "ls-tree", "-r", "--name-only", merged(repo) or "HEAD") or ""


def understood_by(db, source):
    """{(service, file): names of people here today who understand it}"""
    found = {}
    for service, in db.execute("SELECT id FROM services"):
        for file in files_of(source / "repos" / service).splitlines():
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


def knowledge_at_risk(db, source):
    """Return ({person: files only they understand}, files nobody understands)."""
    alone, nobody = defaultdict(list), []
    for (service, file), names in sorted(understood_by(db, source).items()):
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

    found = []
    for document in read_json(source / "documents.json"):
        text, reasons = document["text"], set()
        for service, file, key, old in changes:
            # Numbers and "true" appear in documents for many other reasons.
            if not re.fullmatch(r"[A-Za-z][\w-]{3,}", old) or old.lower() == "false":
                continue
            if says(text, service) and says(text, old):
                repo = source / "repos" / service
                now = (read_settings(repo, merged(repo), file) or {}).get(key)
                if now and now != old:
                    reasons.add(f"it mentions {old}, but {service} now uses {now}")
        for team in closed:
            if says(text, f"{team} team") or says(text, f"team {team}"):
                reasons.add(f"it mentions the {team} team, which no longer exists")
        if reasons:
            found.append({"title": document["title"], "last_updated": document["last_updated"],
                          "why": sorted(reasons)})
    return found


def company_overview(db, source):
    alone, nobody = knowledge_at_risk(db, source)
    unclear = db.execute("SELECT COUNT(*) FROM involvement WHERE kind = 'unclear'").fetchone()[0]
    return {
        "services_without_a_valid_team_on_record": without_a_valid_team(db),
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
