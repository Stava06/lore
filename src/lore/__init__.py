from pathlib import Path

from lore.collect import collect
from lore.database import create

SOURCE = Path("build")


def main() -> None:
    db = create(SOURCE / "lore.db")
    collect(db, SOURCE)

    rows = db.execute("""
        SELECT commits.date, people.name, people.active, commits.linked_by, commits.title
        FROM commits LEFT JOIN people ON people.id = commits.person_id
        WHERE commits.service = 'reports-api'
        ORDER BY commits.date
    """)
    for date, name, active, linked_by, title in rows:
        status = " (left)" if active == 0 else ""
        print(f"{date}  {name or 'unknown'}{status}  [{linked_by}]  {title}")
