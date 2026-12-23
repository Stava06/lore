import argparse
from pathlib import Path

from lore.collect import collect
from lore.database import create
from lore.state import check_all, load_topics

SOURCE = Path("build")
TOPICS = Path("topics.yaml")


def show_state(db):
    rows = db.execute("""
        SELECT topic, result, service, source FROM state ORDER BY topic, result, service
    """)
    for topic, result, service, source in rows:
        print(f"{topic}  {result:<10} {service:<18} {source or 'no source'}")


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
    check_all(db, SOURCE / "repos", load_topics(TOPICS))

    if args.command == "state":
        show_state(db)
    else:
        show_history(db, args.service)
