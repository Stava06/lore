import argparse
import json
import sys
from pathlib import Path

from lore.classify import classify_all
from lore.collect import collect
from lore.corrections import NotAllowed, record, what_people_said
from lore.database import create
from lore.detect import detect_topics
from lore.ownership import decide_all
from lore.state import check_all
from lore.understand import understand_all

SOURCE = Path("build")


def show_state(db):
    topics = db.execute("SELECT rowid, name, ticket, evidence FROM topics").fetchall()
    for topic, name, ticket, evidence in topics:
        rows = db.execute("""
            SELECT result, service, source FROM state
            WHERE topic = ? ORDER BY result, service
        """, (topic,)).fetchall()
        moved = sum(result == "moved" for result, _, _ in rows)
        print(f"{name} [{ticket or 'no ticket'}]: {moved} of {len(rows)} moved")
        print(f"  noticed from: {evidence}")
        for result, service, source in rows:
            print(f"  {result:<10} {service:<18} {source or 'no source'}")


def show_history(db, service):
    rows = db.execute("""
        SELECT commits.date, people.name, people.active, commits.linked_by, commits.title
        FROM commits LEFT JOIN people ON people.id = commits.person_id
        WHERE commits.service = ?
        ORDER BY commits.date
    """, (service,))
    for date, name, active, linked_by, title in rows:
        status = " (left)" if active == 0 else ""
        print(f"{date}  {name or 'unknown'}{status}  [{linked_by}]  {title}")


def show_people(db, service):
    rows = db.execute("""
        SELECT involvement.pr, people.name, people.active, part, kind, decided_by, reason
        FROM involvement LEFT JOIN people ON people.id = involvement.person_id
        WHERE involvement.service = ?
        ORDER BY involvement.pr, part
    """, (service,))
    for pr, name, active, part, kind, decided_by, reason in rows:
        status = " (left)" if active == 0 else ""
        print(f"#{pr}  {(name or 'unknown') + status:<20} {part:<9} {kind:<14} [{decided_by}] {reason or ''}")


def show_owners(db):
    labels = {"registered": "registered", "decided": "decided by Lore",
              "needs_manager": "not settled", "confirmed": "confirmed"}
    rows = db.execute("""
        SELECT service, team, status, evidence, ask, confirmed_by, registered_owner
        FROM ownership JOIN services ON services.id = ownership.service
        ORDER BY status, service
    """)
    for service, team, status, evidence, ask, confirmed_by, registered in rows:
        print(f"{service}: {team or 'nobody'}  [{labels[status]}]")
        if confirmed_by:
            print(f"  by: {confirmed_by}")
        if status in ("registered", "confirmed"):
            continue
        print(f"  the record says: {registered}")
        for kind, teams in json.loads(evidence).items():
            found = ", ".join(f"{name} (#{', #'.join(map(str, prs))})" for name, prs in teams.items())
            print(f"  {kind}: {found}")
        for refused in sorted(what_people_said(db, service)[1]):
            print(f"  {refused} said: not ours")
        if ask:
            print(f"  ask to settle it: {ask}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="lore")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("state", help="what is true today, checked in the code")
    history = commands.add_parser("history", help="what happened in one service")
    history.add_argument("service")
    people = commands.add_parser("people", help="what each person did in one service")
    people.add_argument("service")
    commands.add_parser("owners", help="which team is responsible for each service")
    for name, text in (("confirm", "say that the named team is responsible"),
                       ("not-ours", "say that the named team is not responsible"),
                       ("assign", "for managers: choose the responsible team")):
        command = commands.add_parser(name, help=text)
        command.add_argument("service")
        if name == "assign":
            command.add_argument("team")
        command.add_argument("--as", dest="person", required=True, help="your id")
    args = parser.parse_args()

    db = create(SOURCE / "lore.db")
    collect(db, SOURCE)
    detect_topics(db, SOURCE)
    check_all(db, SOURCE / "repos")
    classify_all(db, SOURCE)

    if args.command == "state":
        show_state(db)
    elif args.command == "history":
        show_history(db, args.service)
    else:
        if not understand_all(db, SOURCE):
            print("The local model is not running, so some cases stay unclear.\n")
        if args.command == "people":
            show_people(db, args.service)
        else:
            decide_all(db, SOURCE)
            if args.command != "owners":
                try:
                    record(db, args.service, args.command.replace("-", "_"),
                           args.person, getattr(args, "team", None))
                except NotAllowed as problem:
                    sys.exit(str(problem))
                decide_all(db, SOURCE)
            show_owners(db)
