"""Decide which team is responsible for each service, and show why."""

import json
from collections import Counter, defaultdict

from lore.classify import load_migrations
from lore.collect import pr_number, read_json
from lore.corrections import manages, what_people_said
from lore.statements import latest_statement

# Which kind of evidence each involvement gives.
# Cleaning up and approving without comments are not here, so they never count.
EVIDENCE = {
    "introduced": "work",
    "extended": "work",
    "fixed": "failures",
    "designed": "reviews",
    "reviewed": "reviews",
}


def leader(teams):
    """Return the team with the most pull requests, or None on a tie."""
    ranked = sorted(teams, key=lambda team: len(teams[team]), reverse=True)
    if not ranked or (len(ranked) > 1 and len(teams[ranked[0]]) == len(teams[ranked[1]])):
        return None
    return ranked[0]


def strongest(evidence):
    """Return (team, clear). Clear means two kinds agree and none disagrees."""
    leads = Counter(filter(None, (leader(teams) for teams in evidence.values())))
    if not leads:
        return None, False
    team, kinds = leads.most_common(1)[0]
    pull_requests = set().union(*(teams.get(team, set()) for teams in evidence.values()))
    return team, len(leads) == 1 and kinds >= 2 and len(pull_requests) >= 2


def decide(registered, active_teams, evidence, evidence_without_migrations):
    """Return (team, status)."""
    if registered in active_teams:
        # Someone who migrates every service does not own them all.
        team, clear = strongest(evidence_without_migrations)
        if clear and team != registered:
            return registered, "needs_manager"
        return registered, "registered"

    team, clear = strongest(evidence)
    return team, "decided" if clear else "needs_manager"


def gather(db, source):
    """Return {service: {kind: {team: pull requests}}}, with and without migrations."""
    commits = {(service, commit): pr_number(title) for service, commit, title in
               db.execute("SELECT service, hash, title FROM commits")}
    migrations = {(service, commits[service, commit])
                  for found in load_migrations(db).values() for service, commit in found}

    # People count for the team they are in today. People who left do not count.
    rows = [(service, pr, EVIDENCE[kind], team) for service, pr, kind, team in db.execute("""
        SELECT service, pr, kind, team FROM involvement
        JOIN people ON people.id = involvement.person_id
        WHERE active = 1 AND team IS NOT NULL
    """) if kind in EVIDENCE]

    teams = active_teams(db)
    ticket_team = {t["id"]: t["team"] for t in read_json(source / "tickets.json")}
    for pr in read_json(source / "pull_requests.json"):
        team = ticket_team.get(pr["ticket"])
        if team in teams:
            rows.append((pr["service"], pr["number"], "tickets", team))

    every, without = (defaultdict(lambda: defaultdict(lambda: defaultdict(set))) for _ in "12")
    for service, pr, kind, team in rows:
        every[service][kind][team].add(pr)
        if (service, pr) not in migrations:
            without[service][kind][team].add(pr)
    return every, without


def active_teams(db):
    return {row[0] for row in db.execute(
        "SELECT DISTINCT team FROM people WHERE active = 1 AND team IS NOT NULL")}


def manager_to_ask(db, team):
    """The team's manager. Without a team, the person who manages the most people."""
    row = db.execute("""
        SELECT manager FROM people WHERE manager IS NOT NULL AND (team = ?1 OR ?1 IS NULL)
        GROUP BY manager ORDER BY COUNT(*) DESC
    """, (team,)).fetchone()
    return row[0] if row else None


def listen(db, service, registered, active_teams, allowed_teams):
    """Let a clear Slack statement decide. Return (team, status) or None."""
    said = latest_statement(db, service, allowed_teams)
    if said is None or said[0] == registered:
        return None
    team, person = said
    if registered in active_teams and not manages(db, person, registered):
        # Taking a service from a team that still exists needs that team's manager.
        return registered, "needs_manager"
    return team, "stated"


def without_teams(evidence, refused):
    return {kind: {team: prs for team, prs in teams.items() if team not in refused}
            for kind, teams in evidence.items()}


def decide_all(db, source):
    teams = active_teams(db)
    every, without = gather(db, source)
    db.execute("DELETE FROM ownership")
    for service, registered in db.execute("SELECT id, registered_owner FROM services").fetchall():
        settled, refused = what_people_said(db, service)
        confirmed_by = None
        if settled and settled[0] in teams:
            (team, confirmed_by), status = settled, "confirmed"
        else:
            team, status = (
                listen(db, service, registered, teams, teams - refused)
                or decide(registered, teams - refused,
                          without_teams(every[service], refused),
                          without_teams(without[service], refused)))
        evidence = {kind: {name: sorted(prs) for name, prs in found.items()}
                    for kind, found in sorted(every[service].items())}
        ask = manager_to_ask(db, team) if status == "needs_manager" else None
        db.execute("INSERT INTO ownership VALUES (?, ?, ?, ?, ?, ?)",
                   (service, team, status, json.dumps(evidence), ask, confirmed_by))
    db.commit()
