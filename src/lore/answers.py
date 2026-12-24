"""Answer questions from what Lore collected. Every answer says where it comes from."""

import json
import re

from lore.collect import read_json
from lore.conversations import about_the_words, around_the_change, show
from lore.corrections import what_people_said
from lore.gaps import shown_reason
from lore.statements import shown

SKIP = {"the", "and", "for", "how", "who", "what", "why", "with", "does", "was", "are"}
MAX_CHANGE = 2000  # characters
MAX_EVENTS = 20
KNOWS = ("introduced", "designed", "fixed", "extended", "reviewed")
SEARCHED = ["pull requests", "review comments", "tickets", "Slack channels that Lore receives"]
STATUS = {
    "registered": "from the company's ownership record",
    "decided": "decided by Lore, not confirmed by people",
    "stated": "someone who may speak for the team said so in Slack",
    "confirmed": "confirmed by people",
    "needs_manager": "not settled: a manager should decide",
}


def key_words(about):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", about.lower()) if w not in SKIP}


def find_pull_requests(db, about):
    """Return (rows, exact). Exact means every word was found."""
    words = key_words(about)
    rows = db.execute("""
        SELECT service, number, date, title, description, ticket, ticket_title, change, text
        FROM pull_requests ORDER BY date
    """).fetchall()
    scored = [(sum(word in row[-1] for word in words), row) for row in rows]
    best = max((score for score, _ in scored), default=0)
    if best == 0:
        return [], False
    return [row for score, row in scored if score == best], best == len(words)


def note(exact, model_ready):
    notes = []
    if not exact:
        notes.append("Not every word was found, so this may be about something else.")
    if not model_ready:
        notes.append("The local model is not running, so some involvement is unclear.")
    return notes


def nothing(about):
    return {"found": False, "not_known": [f"Lore has nothing about: {about}"]}


def who_knows(db, source, about, model_ready=True):
    found, exact = find_pull_requests(db, about)
    if not found:
        return nothing(about)

    people = {}
    for service, number, date, title, *_ in found:
        for who, name, role, team, active, kind in db.execute("""
            SELECT people.id, name, role, team, active, kind FROM involvement
            JOIN people ON people.id = involvement.person_id
            WHERE service = ? AND pr = ?
        """, (service, number)):
            person = people.setdefault(who, {
                "name": name, "role": role, "team": team, "active": active, "did": []})
            person["did"].append(
                {"what": kind, "source": f"{service}#{number}", "date": date, "title": title})

    explain, touched, left = [], [], []
    for person in people.values():
        if not person.pop("active"):
            left.append(person)
        elif any(item["what"] in KNOWS for item in person["did"]):
            explain.append(person)
        else:
            touched.append(person)
    explain.sort(key=lambda p: -sum(item["what"] in KNOWS for item in p["did"]))

    words = key_words(about)
    names = dict(db.execute("SELECT id, name FROM people WHERE active = 1"))
    access = {role: [names[who] for who in ids if who in names]
              for role, ids in read_json(source / "access.json").items()
              if words & set(role.lower().split("_"))}
    not_known = note(exact, model_ready)
    if not explain:
        not_known.append("Nobody who still works here is known to understand this.")
    return {
        "found": True,
        "can_explain": explain,
        "only_approved_or_cleaned_up": touched,
        "no_longer_here": left,
        "has_access": access,
        "only_one_person_knows": len(explain) == 1,
        "not_known": not_known,
    }


def responsible_team(db, about, model_ready=True):
    services = [row[0] for row in db.execute("SELECT id FROM services ORDER BY id")]
    chosen, exact = [s for s in services if s in about.lower()], True
    if not chosen:
        found, exact = find_pull_requests(db, about)
        chosen = sorted({row[0] for row in found})
    if not chosen:
        return nothing(about)

    names = dict(db.execute("SELECT id, name FROM people"))
    results = []
    for service in chosen:
        team, status, evidence, ask, confirmed_by, registered = db.execute("""
            SELECT team, status, evidence, ask, confirmed_by, registered_owner
            FROM ownership JOIN services ON services.id = ownership.service
            WHERE service = ?
        """, (service,)).fetchone()
        results.append({
            "service": service,
            "team": team,
            "how_we_know": STATUS[status],
            "ownership_record_says": registered,
            "evidence_by_pull_request": json.loads(evidence),
            "confirmed_by": confirmed_by,
            "said_in_slack": shown(db, service),
            "teams_that_said_not_ours": sorted(what_people_said(db, service)[1]),
            "manager_to_ask": names.get(ask),
        })
    return {"found": True, "services": results, "not_known": note(exact, model_ready)}


def current_state(db, source):
    documents = read_json(source / "documents.json")
    results = []
    for topic, name, old, new, ticket in db.execute(
            "SELECT rowid, name, old_value, new_value, ticket FROM topics").fetchall():
        services = {"moved": [], "not_moved": [], "unknown": []}
        for service, result, checked in db.execute(
                "SELECT service, result, source FROM state WHERE topic = ? ORDER BY service",
                (topic,)):
            services[result].append({"service": service, "checked": checked})
        moved = [item["service"] for item in services["moved"]]
        outdated = [
            {"title": doc["title"], "last_updated": doc["last_updated"],
             "why": f"it says {old}, but {service} now uses {new}"}
            for doc in documents for service in moved
            if old in doc["text"] and service in doc["text"]]
        results.append({"migration": name, "ticket": ticket, "from": old, "to": new,
                        **services, "outdated_documents": outdated})
    return {"found": bool(results), "migrations": results,
            "not_known": ["Lore sees only migrations that change a setting in a YAML file."]}


def what_happened(db, source, about, model_ready=True):
    found, exact = find_pull_requests(db, about)
    threads = read_json(source / "slack.json")
    names = dict(db.execute("SELECT id, name FROM people"))
    pull_requests = {(pr["service"], pr["number"]): pr
                     for pr in read_json(source / "pull_requests.json")}
    tickets = {ticket["id"]: ticket for ticket in read_json(source / "tickets.json")}

    talked = about_the_words(threads, key_words(about))
    if not found and not talked:
        return nothing(about)

    events, close = [], []
    for service, number, date, title, description, ticket, ticket_title, change, _ in found[-MAX_EVENTS:]:
        pr = pull_requests[service, number]
        involved = {pr["author"], *pr["approved_by"]}
        close += around_the_change(
            threads, date, involved, f"{title} {description} {ticket_title or ''}")
        people = [
            {"name": name, "part": part, "did": kind, "still_works_here": bool(active)}
            for name, active, part, kind in db.execute("""
                SELECT name, active, part, kind FROM involvement
                JOIN people ON people.id = involvement.person_id WHERE service = ? AND pr = ?
            """, (service, number))]
        events.append({
            "date": date,
            "source": f"{service}#{number}",
            "title": title,
            "description": description or None,
            "ticket": {key: tickets[ticket][key] for key in ("id", "title", "description")}
                      if ticket in tickets else None,
            "review_comments": [{"by": names.get(review["by"], review["by"]),
                                 "comment": review["comment"]} for review in pr["reviews"]],
            "people": people,
            "reason": shown_reason(db, service, number) or {
                "known": None, "note": "Lore did not look for the reason. It may be in the texts above."},
            "code_change": change[:MAX_CHANGE],
        })
    conversations, all_shown = show(close, talked, names)
    not_known = note(exact, model_ready) if found else [
        "No pull request matched. Only Slack conversations were found."]
    if len(found) > MAX_EVENTS:
        not_known.append(f"Only the newest {MAX_EVENTS} of {len(found)} changes are shown.")
    if not all_shown:
        not_known.append("More Slack conversations matched and are not shown.")
    return {
        "found": True,
        "events": events,
        "slack_conversations_that_may_explain": conversations,
        "searched_in": SEARCHED,
        "not_known": not_known,
    }
