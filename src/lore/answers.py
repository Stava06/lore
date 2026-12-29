"""Answer questions from what Lore collected. Every answer says where it comes from."""

import difflib
import json
import re

from lore.collect import read_json
from lore.conversations import about_the_words, around_the_change, show
from lore.corrections import what_people_said
from lore.gaps import shown_reason
from lore.links import all_links, reached
from lore.overview import knowledge_at_risk, says
from lore.ownership import active_teams
from lore.personal import said_about_themselves, stepped_back
from lore.search import texts_of, words_of
from lore.slack import read_threads
from lore.statements import shown
from lore.suggest import APPROVED, all_changes, find_files, first_folder, is_clear, rank

SKIP = {"the", "and", "for", "how", "who", "what", "why", "with", "does", "was", "are"}
MAX_CHANGE = 2000  # characters
MAX_EVENTS = 20
MAX_TRACES = 5  # tickets and conversations of one person
MAX_PEOPLE = 3  # to suggest for some files
MAX_BECAUSE = 3  # changes that explain why a person is suggested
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


def find_pull_requests(db, about, other_words=()):
    """Return (rows, note). The note is None when every word was found, and otherwise says what is missing."""
    words = key_words(about)
    rows = db.execute("""
        SELECT service, number, date, title, description, ticket, ticket_title, change, text
        FROM pull_requests ORDER BY date
    """).fetchall()
    exact = [row for row in rows if words and all(word in row[-1] for word in words)]
    if exact:
        return exact, None
    close = texts_of(db).closest(about, other_words)
    has = {word for found in close for word in found.words}
    note = "No change has all of these words, so this may be about something else."
    if has:
        note += f" Found: {', '.join(sorted(has))}."
    if missing := sorted(set(words_of(about).values()) - has):
        note += f" Not found: {', '.join(missing)}."
    if other := sorted({word for found in close for word in found.other}):
        note += f" Found by other words: {', '.join(other)}."
    keys = {found.key for found in close}
    return [row for row in rows if row[:2] in keys], note


def note(missing, model_ready):
    notes = [missing] if missing else []
    if not model_ready:
        notes.append("The local model is not running, so some involvement is unclear.")
    return notes


def nothing(about):
    return {"found": False, "not_known": [f"Lore has nothing about: {about}"]}


def who_knows(db, source, about, model_ready=True, other_words=()):
    found, missing = find_pull_requests(db, about, other_words)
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
    back = stepped_back(db)
    for who, person in people.items():
        services = {item["source"].split("#")[0] for item in person["did"]}
        person["says_no_longer_responsible_for"] = sorted(s for s in services if (s, who) in back)
        if not person.pop("active"):
            left.append(person)
        elif any(item["what"] in KNOWS for item in person["did"]):
            explain.append(person)
        else:
            touched.append(person)
    # Someone who stepped back can still explain, but comes last.
    explain.sort(key=lambda p: (bool(p["says_no_longer_responsible_for"]), -sum(item["what"] in KNOWS for item in p["did"])))

    words = key_words(about)
    names = dict(db.execute("SELECT id, name FROM people WHERE active = 1"))
    access = {role: [names[who] for who in ids if who in names]
              for role, ids in read_json(source / "access.json").items()
              if words & set(role.lower().split("_"))}
    not_known = note(missing, model_ready)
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


def who_to_ask(db, files, model_ready=True):
    """Suggest people for some files, best first, and show the changes that this comes from."""
    asked, unknown = find_files(db, files)
    if not asked:
        return {"found": False, "not_known": [f"Lore knows no file or service called {name}." for name in unknown]}

    people = {who: (name, role, team, active) for who, name, role, team, active in
              db.execute("SELECT id, name, role, team, active FROM people")}
    ranked = [found for found in rank(asked, all_changes(db)) if found[0] in people]
    here = [found for found in ranked if people[found[0]][3]]
    services = sorted({first_folder(file) for file in asked})
    back = {who for service, who in stepped_back(db) if service in services}
    # Someone who stepped back can still explain, but comes last.
    here.sort(key=lambda found: found[0] in back)

    did = {(f"{service}#{number}", who): kind for service, number, who, kind in
           db.execute("SELECT service, pr, person_id, kind FROM involvement")}
    titles = {f"{service}#{number}": (date, title) for service, number, date, title in
              db.execute("SELECT service, number, date, title FROM pull_requests")}

    def shown_change(who, change):
        date, title = titles[change.name]
        return {"what": did[change.name, who], "source": change.name, "date": date, "title": title,
                "changed_these_files": bool(asked & change.files)}

    suggested = []
    for who, _, gave in here[:MAX_PEOPLE]:
        near = [change for _, change in gave if services_of(change) & set(services)]
        name, role, team, _ = people[who]
        suggested.append({
            "name": name, "role": role, "team": team,
            "because": [shown_change(who, change) for change in near[:MAX_BECAUSE]],
            "changes_in_these_services": len(near),
            "only_approved": all(change.did[who] == APPROVED for change in near),
            "says_no_longer_responsible": who in back})
    suggested = [person for person in suggested if person["because"]]

    not_known = [f"Lore knows no file or service called {name}." for name in unknown]
    if not model_ready:
        not_known.append("The local model is not running, so what people did is described less exactly.")
    if not suggested:
        not_known.append("Nobody who still works here has worked on these files or near them.")
    elif not any(change["changed_these_files"] for person in suggested for change in person["because"]):
        not_known.append("Nobody here has worked on these files themselves. These people worked near them.")
    return {
        "found": bool(suggested),
        "ask": suggested,
        "first_is_far_ahead": bool(suggested) and is_clear(here),
        "knew_it_best_but_left": [people[who][0] for who, *_ in ranked[:1] if not people[who][3]],
        "responsible_teams": [{"service": service, "team": team, "how_we_know": STATUS[status]}
                              for service, team, status in db.execute(
                                  "SELECT service, team, status FROM ownership ORDER BY service")
                              if service in services],
        "not_known": not_known,
    }


def services_of(change):
    return {first_folder(file) for file in change.files}


def name_words(text):
    return set(re.findall(r"\w+", text.lower())) - {"team", "the"}


def close_names(asked, known):
    """The names that were probably meant, when no name was found as it is written."""
    return {close for word in asked if len(word) > 3
            for close in difflib.get_close_matches(word, sorted(known), 1, 0.8)}


def work_of(db, who):
    """Everything a person did in pull requests, newest first."""
    return [{"what": kind, "service": service, "source": f"{service}#{number}", "date": date, "title": title}
            for kind, service, number, date, title in db.execute("""
                SELECT kind, involvement.service, pr, date, title FROM involvement
                JOIN pull_requests ON pull_requests.service = involvement.service AND number = pr
                WHERE person_id = ? ORDER BY date DESC, pull_requests.rowid DESC
            """, (who,))]


def asked_for(db, source, who):
    """Tickets that a person opened, newest first. They can say why something was needed."""
    services = {}
    for ticket, service in db.execute("SELECT DISTINCT ticket, service FROM pull_requests WHERE ticket IS NOT NULL"):
        services.setdefault(ticket, []).append(service)
    found = [{"ticket": ticket["id"], "title": ticket["title"], "date": ticket.get("created"),
              "changed_services": sorted(services.get(ticket["id"], []))}
             for ticket in read_json(source / "tickets.json") if ticket.get("requested_by") == who]
    return sorted(found, key=lambda ticket: ticket["date"] or "", reverse=True)


def talked_about(db, source, who):
    """Slack conversations that name a service, with what this person wrote, newest first."""
    services = [service for service, in db.execute("SELECT id FROM services ORDER BY id")]
    found = []
    for thread in read_threads(source):
        wrote = [message["text"] for message in thread["messages"] if message["by"] == who]
        text = " ".join(message["text"] for message in thread["messages"])
        about = [service for service in services if says(text, service)]
        if wrote and about:
            found.append({"services": about, "date": thread["date"], "channel": thread["channel"], "wrote": wrote})
    return sorted(found, key=lambda talk: talk["date"], reverse=True)


def who_asked(db, source, service, number):
    """(name, still works here, ticket) of the person who asked for a change, or None."""
    ticket, = db.execute("SELECT ticket FROM pull_requests WHERE service = ? AND number = ?",
                         (service, number)).fetchone()
    who = next((t.get("requested_by") for t in read_json(source / "tickets.json") if t["id"] == ticket), None)
    row = db.execute("SELECT name, active FROM people WHERE id = ?", (who,)).fetchone()
    return row and (row[0], bool(row[1]), ticket)


def known_services(did):
    """The services that a person understands, best known first. Approving and cleaning up do not count."""
    services = {}
    for item in did:
        if item["what"] in KNOWS:
            services.setdefault(item["service"], []).append(item)
    return [{"service": service, "did": sorted({item["what"] for item in items}, key=KNOWS.index),
             "changes": len(items), "last": items[0]["date"]}
            for service, items in sorted(services.items(), key=lambda pair: -len(pair[1]))]


def who_is(db, source, name, with_changes=False, model_ready=True):
    """Find people and teams by name. Several people can match a first name.

    Someone can have thousands of changes, so the changes are returned only when they are asked for.
    """
    asked = name_words(name)
    people = db.execute("SELECT id, name, role, team, active, manager FROM people ORDER BY name").fetchall()
    names = {row[0]: row[1] for row in people}
    known = set().union(*(name_words(text) for text in [*names.values(), *active_teams(db)]))
    guessed = not asked & known
    if guessed:
        asked = close_names(asked, known)
    teams = [team for team in sorted(active_teams(db)) if name_words(team) <= asked]
    in_a_team = set().union(*map(name_words, teams))
    scores = {row[0]: len(name_words(row[1]) & (asked - in_a_team)) for row in people}
    best = max(scores.values(), default=0)
    found = [row for row in people if best and scores[row[0]] == best]
    if not found and not teams:
        return {"found": False, "not_known": [f"Nobody and no team called {name} is in the HR list."]}

    access = read_json(source / "access.json")
    alone, _ = knowledge_at_risk(db)
    shown_people = []
    for who, full_name, role, team, active, manager in found:
        did, asks, talks = work_of(db, who), asked_for(db, source, who), talked_about(db, source, who)
        changes = {"latest_changes": did[:MAX_EVENTS],
                   "older_changes_not_shown": len(did[MAX_EVENTS:])} if with_changes else {}
        shown_people.append({
            "name": full_name,
            "role": role,
            "team": team,
            "still_works_here": bool(active),
            "manager": names.get(manager),
            "manages": [row[1] for row in people if row[5] == who and row[4]],
            "understands": known_services(did),
            "said_about_being_responsible": [
                {key: said[key] for key in ("service", "kind", "date", "channel", "quote")}
                for (_, person), said in said_about_themselves(db).items() if person == who],
            "took_part_in_changes": len(did),
            "asked_for": asks[:MAX_TRACES],
            "tickets_opened": len(asks),
            "talked_in_slack_about": talks[:MAX_TRACES],
            "slack_conversations": len(talks),
            **changes,
            "has_access": sorted(role for role, ids in access.items() if who in ids),
            "files_only_they_understand": alone.get(full_name, []) if active else [],
        })
    not_known = [] if model_ready else note(True, model_ready)
    if guessed:
        not_known.append("No name is written like this, so this is the closest one. It may be someone else.")
    if found and best < len(asked - in_a_team):
        not_known.append("Not every part of the name was found, so this may be someone else.")
    if len(found) > 1:
        not_known.append("More than one person matches this name.")
    if found:
        not_known.append("What someone understands comes from their code and reviews. Opening a ticket or talking "
                         "in Slack does not show it, so these are listed apart. People may know more than they show.")
    return {
        "found": True,
        "people": shown_people,
        "teams": [{
            "team": team,
            "members": [{"name": row[1], "role": row[2]} for row in people if row[3] == team and row[4]],
            "responsible_for": [{"service": service, "how_we_know": STATUS[status]}
                                for service, status in db.execute(
                                    "SELECT service, status FROM ownership WHERE team = ? ORDER BY service",
                                    (team,))],
        } for team in teams],
        "not_known": not_known,
    }


def responsible_team(db, about, model_ready=True, other_words=()):
    services = [row[0] for row in db.execute("SELECT id FROM services ORDER BY id")]
    chosen, missing = [s for s in services if s in about.lower()], None
    if not chosen:
        found, missing = find_pull_requests(db, about, other_words)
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
            "people_said_about_themselves": [
                {key: said[key] for key in ("person", "kind", "date", "channel", "quote")}
                for (where, _), said in said_about_themselves(db).items() if where == service],
            "teams_that_said_not_ours": sorted(what_people_said(db, service)[1]),
            "manager_to_ask": names.get(ask),
        })
    return {"found": True, "services": results, "not_known": note(missing, model_ready)}


HOW_LINKED = {
    "call": "Calls it, and fails or waits when it is down",
    "start": "Must start after it",
    "import": "Uses its code, so a change there can break it",
    "event": "Listens to its events. When it is down, no new events come, and the rest goes on",
}


def connected_services(db, about):
    """What a service needs, and everything that may stop when it stops, with the code that shows it."""
    services = [service for service, in db.execute("SELECT id FROM services ORDER BY LENGTH(id) DESC, id")]
    service = next((name for name in services if says(about.lower(), name.lower())), None) or next(
        (name for name in services if says(about.lower(), name.removesuffix("-api").lower())), None)
    if service is None:
        return {"found": False, "not_known": [f"Lore knows no service called {about}."]}
    links, teams = all_links(db), dict(db.execute("SELECT service, team FROM ownership"))

    def shown(name, link):
        return {"service": name, "responsible_team": teams.get(name), "how": HOW_LINKED[link["kind"]],
                **({"event": link["event"]} if link["event"] else {}),
                "seen_in": link["line"], "code": link["text"], "lines_like_this": link["times"]}
    ways = reached(links, service)
    return {
        "found": True, "service": service, "responsible_team": teams.get(service),
        "needs": [shown(link["needs"], link) for link in links if link["service"] == service],
        "needed_by": [shown(link["service"], link) for link in links if link["needs"] == service],
        "may_also_be_affected": [{"service": name, "responsible_team": teams.get(name), "through": way[1:-1]}
                                 for name, way in ways.items() if len(way) > 2],
        "not_known": ["Lore reads addresses, imports and names of events in the newest merged code and in Compose files. "
                      "It does not see names that are put together while the program runs, so there can be more links."],
    }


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


def what_happened(db, source, about, model_ready=True, other_words=()):
    found, missing = find_pull_requests(db, about, other_words)
    threads = read_threads(source)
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
            "asked_for_by": {"name": asker[0], "still_works_here": asker[1]}
                            if (asker := who_asked(db, source, service, number)) else None,
            "review_comments": [{"by": names.get(review["by"], review["by"]),
                                 "comment": review["comment"]} for review in pr["reviews"]],
            "people": people,
            "reason": shown_reason(db, service, number) or {
                "known": None, "note": "Lore did not look for the reason. It may be in the texts above."},
            "code_change": change[:MAX_CHANGE],
        })
    conversations, all_shown = show(close, talked, names)
    not_known = note(missing, model_ready) if found else [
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
