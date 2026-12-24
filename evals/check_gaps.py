"""Check whether the search finds written reasons, and says "not known" when there are none.

    uv run python evals/check_gaps.py development [--one-round]
    uv run python evals/check_gaps.py final
"""

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import yaml

from lore.database import create
from lore.gaps import ROUNDS, find_gaps, investigate, open_library
from lore.pipeline import prepare
from lore.understand import MODEL

ROOT = Path(__file__).parent.parent


def add_to(source, cases, first_pr):
    """Put what the cases add into the copy of the company."""
    files = {name: json.loads((source / f"{name}.json").read_text(encoding="utf-8"))
             for name in ("slack", "tickets", "documents", "pull_requests")}
    for case in cases:
        added = case.get("add", {})
        for name in ("slack", "tickets", "documents"):
            files[name] += added.get(name, [])
        for ticket in files["tickets"]:
            ticket["description"] = added.get("ticket_text", {}).get(ticket["id"], ticket["description"])
        if "comment" in added:
            service, number = first_pr[case["gap"]]
            pr = next(p for p in files["pull_requests"]
                      if (p["service"], p["number"]) == (service, number))
            pr["reviews"][0]["comment"] = added["comment"]
    for name, data in files.items():
        (source / f"{name}.json").write_text(json.dumps(data, default=str), encoding="utf-8")


def grade(case, quote):
    said = (quote or "").lower()
    if case["expect"] is None:
        return "right" if quote is None else "INVENTED"
    if quote is None:
        return "missed"
    accepted = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    return "right" if any(words in said for words in accepted) else "WRONG REASON"


def main():
    cases = yaml.safe_load((ROOT / "evals/gaps.yaml").read_text(encoding="utf-8"))[sys.argv[1]]
    rounds = 0 if "--one-round" in sys.argv else ROUNDS
    db, _ = prepare(ROOT / "build-large")
    gaps = {}
    for service, number, about in find_gaps(db, ROOT / "build-large"):
        name = f"{service}/{about}" if ":" not in about else (
            f"{service} config.yaml {about.split(':')[0]}")
        if "kafka -> rabbitmq" in about:
            name += " rabbitmq"
        gaps[name] = (service, number, about)
    first_pr = {name: gap[:2] for name, gap in gaps.items()}

    results = []
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "company"
        shutil.copytree(ROOT / "build-large", source, ignore=shutil.ignore_patterns("repos", "lore.*"))
        add_to(source, cases, first_pr)
        library = open_library(db, source)
        answers = create(":memory:")  # nothing is remembered from earlier runs
        for case in cases:
            service, number, about = gaps[case["gap"]]
            title, day, ticket = db.execute("""
                SELECT title, date, ticket FROM pull_requests WHERE service = ? AND number = ?
            """, (service, number)).fetchone()
            change = {"service": service, "title": title, "date": day, "what_changed": about}
            began = time.time()
            id_, quote, steps = investigate(
                answers, library, change, [f"{service}#{number}", *([ticket] if ticket else [])],
                MODEL, rounds)
            result = grade(case, quote)
            results.append((case, result))
            print(f"{result:13}{time.time() - began:5.1f}s  {case['gap']} ({case['kind']})\n"
                  f"               {id_}: {quote}\n               {steps}", flush=True)
    for label, wanted in (("with a written reason", True), ("without one", False)):
        group = [result for case, result in results if (case["expect"] is not None) == wanted]
        print(f"{label}: {group.count('right')} of {len(group)} right")
    print("wrong or invented reasons:", sum(r in ("INVENTED", "WRONG REASON") for _, r in results))


if __name__ == "__main__":
    main()
