import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from lore import slack
from lore.answers import who_to_ask
from lore.corrections import NotAllowed, record, what_people_said
from lore.overview import company_overview
from lore.pipeline import after_a_correction, only_one_writer, prepare_to_answer, update, watch
from lore.setup import answer, may_answer, open_questions, start
from lore.statements import shown

SOURCE = Path(os.environ.get("LORE_SOURCE", "build"))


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
              "needs_manager": "not settled", "confirmed": "confirmed",
              "stated": "said in Slack"}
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
        for said in shown(db, service):
            note = "" if said["can_change_the_decision"] else " (does not change the decision)"
            print(f"  {said['by']}, {said['date']}, #{said['channel']}: \"{said['quote']}\"{note}")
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
    ask = commands.add_parser("ask", help="who to ask about some files, best first")
    ask.add_argument("files", nargs="+", metavar="file", help="for example reports-api/export.py, or a service")
    commands.add_parser("owners", help="which team is responsible for each service")
    for name, text in (("confirm", "say that the named team is responsible"),
                       ("not-ours", "say that the named team is not responsible"),
                       ("assign", "for managers: choose the responsible team")):
        command = commands.add_parser(name, help=text)
        command.add_argument("service")
        if name == "assign":
            command.add_argument("team")
        command.add_argument("--as", dest="person", required=True, help="your id")
    commands.add_parser("overview", help="what needs attention in the whole company")
    commands.add_parser("gaps", help="important changes, and why they were made if it is known")
    setup = commands.add_parser("setup", help="once: settle what Lore could not settle alone")
    setup.add_argument("--as", dest="person", help="your id. Without it, only show the questions")
    talk = commands.add_parser("slack", help="read approved public Slack channels")
    actions = talk.add_subparsers(dest="action", required=True)
    connect = actions.add_parser("connect", help="choose the channels, and read them")
    connect.add_argument("channels", nargs="+", metavar="channel")
    same = actions.add_parser("link", help="say who a Slack account is, when HR has another email")
    same.add_argument("email")
    same.add_argument("person", help="the id in the HR list")
    actions.add_parser("read", help="read the chosen channels again now")
    actions.add_parser("status", help="which channels are read, and when that last worked")
    actions.add_parser("disconnect", help="delete the token and the copy of the messages")
    commands.add_parser("watch", help="update after every merge and print what changed")
    commands.add_parser("serve", help="start the MCP server for an AI assistant")
    args = parser.parse_args()

    if args.command == "serve":
        from lore.server import serve
        serve(SOURCE)
        return
    if args.command == "watch":
        print("Watching for merges. Press Ctrl+C to stop.", flush=True)
        try:
            watch(SOURCE, lambda time, text: print(f"{time[11:19]}  {text}", flush=True))
        except KeyboardInterrupt:
            pass
        return
    if args.command == "slack":
        run_slack(args)
        return
    if args.command in ("confirm", "not-ours", "assign"):
        correct(args)
        return

    if args.command == "setup":
        run_setup(args.person)
        return

    db, model_ready, problem = prepare_to_answer(SOURCE)
    if problem:
        print(f"This may be out of date. {problem}\n")
    if not model_ready:
        print("The local model is not running, so some cases stay unclear.\n")

    if args.command == "state":
        show_state(db)
    elif args.command == "overview":
        print(json.dumps(company_overview(db, SOURCE), indent=2, ensure_ascii=False))
    elif args.command == "history":
        show_history(db, args.service)
    elif args.command == "gaps":
        show_gaps(db)
    elif args.command == "people":
        show_people(db, args.service)
    elif args.command == "ask":
        show_who_to_ask(db, args.files)
    else:
        show_owners(db)


def run_slack(args):
    if args.action == "disconnect":
        slack.disconnect(SOURCE)
        print("Disconnected. The token and the messages are deleted here. Remove the app in Slack too.\n"
              "Quotes that Lore already used may stay in its database, build/lore.db.")
        return
    if args.action == "status":
        state = slack.status(SOURCE)
        if state is None:
            print("Slack is not connected.")
            return
        saved = json.loads(slack.copy_of(SOURCE).read_text(encoding="utf-8"))
        print(f"Channels: {', '.join('#' + name for name in saved['channels'].values())}")
        print(f"Conversations: {len(saved['threads'])}. Last read: {state['read_at']}")
        if state["problem"]:
            print(f"Problem: {state['problem']}")
        return
    try:
        if args.action == "link":
            slack.link(SOURCE, args.email, args.person)
            print(f"Messages from {args.email} now count as written by {args.person}.")
            return
        channels = None
        if args.action == "connect":
            token = slack.saved_token()
            new = token is None
            if new:
                token = getpass.getpass("Bot token of the Slack app (xoxb-..., it is not shown): ").strip()
            if not token.startswith("xoxb-"):
                sys.exit("Use the bot token, which starts with xoxb-. Other tokens can see more than Lore should.")
            channels = slack.find_channels(token, args.channels)
            if new:
                slack.save_token(token)
        print("Reading Slack. The first time can take a few minutes.", flush=True)
        count = slack.read_slack(SOURCE, channels)
    except (OSError, ValueError) as problem:
        sys.exit(str(problem))
    print(f"Read {count} conversations. Lore uses them from the next question.")


def show_who_to_ask(db, files):
    found = who_to_ask(db, files)
    for person in found.get("ask", []):
        print(f"{person['name']}, {person['team']}")
        for change in person["because"]:
            where = "these files" if change["changed_these_files"] else "near them"
            print(f"    {change['what']:<14} {where:<12} {change['date']}  {change['title']} ({change['source']})")
    for text in found["not_known"]:
        print(text)


def show_gaps(db):
    for service, number, about, source, quote in db.execute(
            "SELECT service, pr, about, source, quote FROM reasons ORDER BY source IS NULL, service, pr"):
        print(f"{service}#{number} ({about})")
        print(f"    \"{quote}\" ({source})" if source else "    reason not known")


def ask_text(question):
    if question["kind"] == "team":
        guess = f"Lore thinks {question['team']}." if question["team"] else "Lore could not tell."
        return (f"Which team is responsible for {question['service']}? "
                f"The record says {question['record']}. {guess}")
    return f"Why was this done: {question['title']} ({question['service']}#{question['pr']})?"


def run_setup(person):
    with only_one_writer(SOURCE):
        db, model_ready = update(SOURCE)
        if not model_ready:
            sys.exit("Start the local model first. Without it, Lore would ask about things it can find alone.")
        start(db)
        questions = open_questions(db)
        names = dict(db.execute("SELECT id, name FROM people WHERE active = 1"))
        mine = [q for q in questions if person and may_answer(db, q, person)]
        db.close()

    if person is None:
        for kind, title in (("team", "To settle"), ("reason", "Optional: reasons that nobody wrote down")):
            group = [q for q in questions if q["kind"] == kind]
            if group:
                print(f"{title} ({len(group)})")
            for who in dict.fromkeys(q["ask"] for q in group):
                print(f"  {names.get(who, 'Nobody to ask')}: uv run lore setup --as {who}")
                for question in group:
                    if question["ask"] == who:
                        print(f"    - {ask_text(question)}")
        print("Lore works without these answers." if questions else "The setup is finished.")
        return
    if person not in names:
        sys.exit(f"{person} does not work here.")

    print(f"Questions for {names[person]}: {len(mine)}. Press Enter to skip one. It will not be asked again."
          if mine else f"There is nothing to ask {names[person]}.")
    for place, question in enumerate(mine, 1):
        print(f"\n{place}. {ask_text(question)}")
        while True:
            try:
                text = input("   yes / no / name of the team: " if question["kind"] == "team" else "   ")
            except (EOFError, KeyboardInterrupt):
                print("\nStopped. The other questions are still open.")
                return
            # Nothing is locked while a person is thinking, so everything is checked again here.
            with only_one_writer(SOURCE):
                db, _ = update(SOURCE)
                try:
                    answer(db, question["id"], person, text)
                    after_a_correction(db, SOURCE)
                    break
                except NotAllowed as problem:
                    print(f"   {problem}")
                    if question["id"] not in {q["id"] for q in open_questions(db)}:
                        break
                finally:
                    db.close()
    if mine:
        print("\nSaved. Lore continues alone from here.")


def correct(args):
    """Save what a person said. No update may replace the database in the meantime."""
    with only_one_writer(SOURCE):
        db, _ = update(SOURCE)
        try:
            record(db, args.service, args.command.replace("-", "_"),
                   args.person, getattr(args, "team", None))
        except NotAllowed as problem:
            sys.exit(str(problem))
        after_a_correction(db, SOURCE)
        show_owners(db)
