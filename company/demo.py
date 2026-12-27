"""Show what Lore does, in about three minutes.

    uv run python company/demo.py             # press Enter between the steps
    uv run python company/demo.py --no-wait   # everything at once
    uv run python company/demo.py --saved     # without the local model, also when it is installed

It builds a new copy of the small company in a temporary folder and deletes it at the end,
so it can run again and again and never touches build/. Nothing here is a fixed answer:
Lore works everything out while the demo runs. Without the local model it uses answers
that the model gave earlier (saved.py), and says so.
The demo starts each update itself. In normal use `lore watch` or the server does it.
"""

import contextlib
import io
import json
import sys
import tempfile
import time
from pathlib import Path

import build as company
import saved
from merge import merge

from lore.answers import responsible_team, who_knows
from lore.changes import recent
from lore.gaps import shown_reason
from lore.pipeline import after_a_correction, prepare
from lore.setup import answer, open_questions, start

WAIT = "--no-wait" not in sys.argv
MESSAGE = ("chat-api woke customers up with messages at three in the morning, "
           "and two of them left us. That is why it is quiet at night now.")


def build_company(folder):
    """Build a new copy of the small company and return where it is."""
    company.BUILD = Path(folder) / "build"
    company.REPOS = company.BUILD / "repos"
    with contextlib.redirect_stdout(io.StringIO()):
        company.main()
    return company.BUILD


def merge_quiet_hours(source):
    merge(source, "chat-api", "noa", "noa@acme.example", "Add quiet hours",
          {"quiet_hours.py": "def is_quiet(hour):\n    return hour >= 22 or hour < 7\n"})


def merge_billing(source):
    merge(source, "billing-api", "omer", "omer@acme.example", "Move billing-api to Keycloak",
          {"config.yaml": "auth: keycloak\n"}, ticket="IDN-4")


def merge_two(source):
    merge_billing(source)
    merge_quiet_hours(source)


def write_in_slack(source, by="daniel", text=MESSAGE):
    path = source / "slack.json"
    threads = json.loads(path.read_text(encoding="utf-8"))
    threads.append({"date": "2026-12-10", "channel": "help",
                    "messages": [{"by": by, "text": text}]})
    path.write_text(json.dumps(threads), encoding="utf-8")


def set_who_works_here(source, gone=None):
    """Mark one person as gone in the HR list, or bring everyone in the story back."""
    path = source / "hr.json"
    people = json.loads(path.read_text(encoding="utf-8"))
    for person in people:
        if person["id"] == gone:
            person["active"], person["left_in_demo"] = False, True
        elif person.pop("left_in_demo", False):
            person["active"] = True
    path.write_text(json.dumps(people), encoding="utf-8")


def step(title):
    if WAIT:
        input("\n[Enter]")
    print(f"\n=== {title} ===\n")


def update(source):
    began = time.time()
    db, model_ready = prepare(source)
    if not model_ready:
        sys.exit("The local model stopped answering. Start Ollama again, or add --saved.")
    print(f"(Lore updated in {time.time() - began:.1f} seconds)\n")
    return db


def news(db, before):
    new = recent(db, 100)[:len(recent(db, 100)) - before]
    for item in reversed(new):
        print(f"  Lore noticed: {item['change']}")


def show_team(db, service):
    found = responsible_team(db, service)["services"][0]
    print(f"  The record says:   {found['ownership_record_says']}")
    print(f"  Lore says:         {found['team']} ({found['how_we_know']})")
    for kind, teams in found["evidence_by_pull_request"].items():
        print(f"    {kind}: " + ", ".join(f"{team} {len(prs)}" for team, prs in teams.items()))


def show_reason(db, service, number):
    reason = shown_reason(db, service, number)
    if reason["known"]:
        print(f"  Why? \"{reason['quote']}\"\n       source: {reason['source']}")
    else:
        print("  Why? Not known. Lore searched and found no written reason.")


def main(source, saved_answers=False):
    print("A fictional company: 12 people, 8 services. Lore reads its Git history, pull requests,\n"
          "tickets, Slack, documents and HR list. " + (
              "The AI model does not run now: its answers were saved earlier."
              if saved_answers else "The AI model runs on this computer."))
    db = update(source)

    step("1. Who is responsible for reports-api?")
    show_team(db, "reports-api")
    print("\n  There is no Growth team anymore. Nobody updated the record.")

    step("2. Who can explain the report export?")
    found = who_knows(db, source, "report export")
    print("  Can explain:       " + ", ".join(p["name"] for p in found["can_explain"]))
    print("  No longer here:    " + ", ".join(p["name"] for p in found["no_longer_here"]))
    print("\n  Lore looks at what people did, not at who changed the last line.")

    step("3. The setup: the only time Lore asks people")
    start(db)
    for question in open_questions(db):
        if question["kind"] == "team":
            print(f"  To {question['ask']}: is {question['team']} responsible for {question['service']}?  yes")
            answer(db, question["id"], question["ask"], "yes")
    after_a_correction(db, source)
    print()
    show_team(db, "reports-api")

    step("4. Two pull requests are merged")
    print("  In normal use, lore watch notices them within seconds.\n")
    before = len(recent(db, 100))
    db.close()
    merge_two(source)
    db = update(source)
    news(db, before)
    number = db.execute("SELECT number FROM pull_requests WHERE title = 'Add quiet hours'").fetchone()[0]
    print(f"\n  The second one, chat-api#{number}, does not say why it was needed.")
    show_reason(db, "chat-api", number)

    step("5. Later, someone mentions it in Slack")
    print(f"  Daniel: {MESSAGE}\n")
    before = len(recent(db, 100))
    db.close()
    write_in_slack(source)
    db = update(source)
    news(db, before)
    show_reason(db, "chat-api", number)
    db.close()
    print("\nThe end. The temporary company was deleted.")


if __name__ == "__main__":
    no_model = "--saved" in sys.argv or not saved.model_is_ready()
    if no_model:
        saved.use_saved_answers()
    with tempfile.TemporaryDirectory() as folder:
        try:
            main(build_company(folder), no_model)
        except (KeyboardInterrupt, EOFError):
            print("\nStopped.")
