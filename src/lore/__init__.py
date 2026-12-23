import argparse
from pathlib import Path

from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.state import check_all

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


def main() -> None:
    parser = argparse.ArgumentParser(prog="lore")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("state", help="what is true today, checked in the code")
    history = commands.add_parser("history", help="what happened in one service")
    history.add_argument("service")
    args = parser.parse_args()

    db = create(SOURCE / "lore.db")
    collect(db, SOURCE)
    detect_topics(db, SOURCE)
    check_all(db, SOURCE / "repos")

    if args.command == "state":
        show_state(db)
    else:
        show_history(db, args.service)
