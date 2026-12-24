"""Check how well the local model reads Slack statements about ownership.

    uv run python evals/check_statements.py [statements_new.yaml]
"""

import json
import sys
import tempfile
from pathlib import Path

import yaml

from lore.database import create
from lore.statements import read_statements

ROOT = Path(__file__).parent.parent


def main():
    cases = yaml.safe_load((ROOT / "evals" / (sys.argv[1:] or ["statements.yaml"])[0]).read_text(encoding="utf-8"))
    right = dangerous = 0
    with tempfile.TemporaryDirectory() as folder:
        for case in cases:
            db = create(":memory:")
            for table, columns in (("people", ":id, :name, :email, :role, :active, :team, :manager"),
                                   ("services", ":id, :does, :registered_owner")):
                file = {"people": "hr"}.get(table, table)
                rows = json.loads((ROOT / f"build-large/{file}.json").read_text(encoding="utf-8"))
                db.executemany(f"INSERT INTO {table} VALUES ({columns})", rows)
            thread = {"date": "2026-11-01", "channel": "test",
                      "messages": [{"by": who, "text": text} for who, text in case["messages"]]}
            (Path(folder) / "slack.json").write_text(json.dumps([thread]), encoding="utf-8")
            if not read_statements(db, Path(folder)):
                raise SystemExit("The local model is not running.")
            row = db.execute("SELECT service, team, kind, counts FROM statements").fetchone()
            found = [*row[:3], bool(row[3])] if row else None
            right += found == case["expect"]
            # The mistake that matters most: changing a decision when it should not.
            wrong_change = bool(found and found[3]) and found != case["expect"]
            dangerous += wrong_change
            mark = "ok   " if found == case["expect"] else "WRONG"
            print(mark, case["messages"][-1][1][:70], "" if mark == "ok   " else
                  f"\n      expected {case['expect']}, got {found}")
    print(f"\n{right} of {len(cases)} right, {dangerous} would wrongly change a decision")


if __name__ == "__main__":
    main()
