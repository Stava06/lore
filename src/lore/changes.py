"""Compare what Lore knew before an update with what it knows after, and say what changed."""

from collections import defaultdict

from lore.links import all_links
from lore.overview import knowledge_at_risk, left_with_access, outdated_documents
from lore.personal import said_about_themselves, without_a_person

MOST_FILES = 3  # with one sentence each. More of the same kind become one sentence


def snapshot(db, source):
    """The conclusions people should hear about when they change."""
    alone, nobody = knowledge_at_risk(db)
    return {
        "teams": {service: team for service, team in
                  db.execute("SELECT service, team FROM ownership")},
        "migrations": {f"{name}|{service}": result for name, service, result in db.execute(
            "SELECT name, service, result FROM state JOIN topics ON topics.rowid = topic")},
        "personal": {f"{said['service']}|{said['person']}": said["kind"]
                     for said in said_about_themselves(db).values()},
        "without_a_person": without_a_person(db),
        "alone": {file: person for person, files in alone.items() for file in files},
        "nobody": nobody,
        "access": [f"{found['person']}|{found['access']}" for found in left_with_access(db, source)],
        "reasons": {f"{service}#{number}": where for service, number, where in db.execute(
            "SELECT service, pr, source FROM reasons WHERE source IS NOT NULL")},
        "links": sorted({f"{link['service']}|{link['needs']}" for link in all_links(db)}),
        "documents": {found["title"]: found["why"] for found in outdated_documents(db, source)},
    }


def in_groups(files, who):
    """One sentence for each file, or one for all of them when a change touched many files of a service."""
    groups = defaultdict(list)
    for file in files:
        groups[file.partition("/")[0], who(file)].append(file)
    for (service, knows), group in groups.items():
        if len(group) <= MOST_FILES:
            yield from (f"{file}: {knows} it now" for file in group)
        else:
            examples = ", ".join(file.partition("/")[2] for file in group[:2])
            yield f"{service}: {knows} {len(group)} files now, for example {examples}"


def differences(before, after):
    """Return one short sentence for each change."""
    found = []
    for service, team in after["teams"].items():
        old = before["teams"].get(service)
        if service in before["teams"] and old != team:
            found.append(f"{service}: responsible team changed from {old or 'nobody'} to {team or 'nobody'}")

    for key, result in after["migrations"].items():
        name, service = key.split("|")
        old = before["migrations"].get(key)
        if old and old != result and result == "moved":
            found.append(f"{service}: moved ({name})")
        elif old == "moved" and result != "moved":
            found.append(f"{service}: no longer moved ({name})")

    for key, kind in after["personal"].items():
        service, person = key.split("|")
        if before["personal"].get(key) != kind:
            now = "no longer responsible for it" if kind == "stopped" else "responsible for it now"
            found.append(f"{service}: {person} says they are {now}")
    for service, now in after["without_a_person"].items():
        if service not in before["without_a_person"]:
            found.append(f"{service}: nobody else in the {now['team']} team has worked on it"
                         + (f", so {now['ask']} should choose someone" if now["ask"] else ""))

    alone = [file for file, person in after["alone"].items() if before["alone"].get(file) != person]
    found += in_groups(alone, lambda file: f"only {after['alone'][file]} understands")
    found += in_groups(sorted(set(after["nobody"]) - set(before["nobody"])), lambda file: "nobody who works here understands")
    at_risk = {*after["alone"], *after["nobody"]}
    for file in sorted({*before["alone"], *before["nobody"]} - at_risk):
        found.append(f"{file}: no longer depends on one person")

    # A snapshot from before Lore knew links has none, and that is not news.
    for now, old, says_ in ((after, before, "needs"), (before, after, "no longer needs")):
        for key in sorted(set(now.get("links", [])) - set(old.get("links", []))) if "links" in before else ():
            found.append(f"{key.split('|')[0]}: {says_} {key.split('|')[1]}")

    for key in sorted(set(after["access"]) - set(before["access"])):
        person, role = key.split("|")
        found.append(f"{person} does not work here but still has access: {role}")
    for change, where in after["reasons"].items():
        if change not in before["reasons"]:
            found.append(f"{change}: found why it was done, in {where}")
    for title in sorted(set(after["documents"]) - set(before["documents"])):
        found.append(f'Document "{title}" is out of date: {", ".join(after["documents"][title])}')
    return found


def recent(db, count=20):
    return [{"noticed_at": time, "change": text} for time, text in db.execute(
        "SELECT time, text FROM noticed ORDER BY id DESC LIMIT ?", (count,))]
