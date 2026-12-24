"""The only time Lore asks people: a short list of what it could not settle alone.

The list is written once, on the first run. What comes up later is never asked.
A skipped question is closed too, so nobody is asked twice.
"""

from datetime import date

from lore.corrections import NotAllowed, may_speak_for, record
from lore.ownership import EVIDENCE, manager_to_ask

LONGEST = 500  # characters in one answer


def start(db):
    """Write the list, unless it was already written. Return True if it was written now."""
    if db.execute("SELECT 1 FROM setup").fetchone():
        return False
    db.execute("INSERT INTO setup VALUES (?)", (str(date.today()),))
    db.execute("""
        INSERT INTO questions (kind, service, about)
        SELECT 'team', service, team FROM ownership
        WHERE status IN ('decided', 'needs_manager') ORDER BY service
    """)
    for service, number, about in db.execute(
            "SELECT service, pr, about FROM reasons WHERE source IS NULL ORDER BY service, pr").fetchall():
        if who_understands(db, service, number, about):  # otherwise nobody here can answer
            db.execute("INSERT INTO questions (kind, service, pr, about) VALUES ('reason', ?, ?, ?)",
                       (service, number, about))
    db.commit()
    return True


def who_understands(db, service, number, file):
    """Ids of people here who worked on this change or on the same file."""
    kinds = ", ".join("?" * len(EVIDENCE))
    return [who for who, in db.execute(f"""
        SELECT person_id FROM involvement JOIN people ON people.id = person_id
        WHERE active = 1 AND kind IN ({kinds}) AND service = ? AND (pr = ? OR pr IN (
            SELECT pr FROM changed_files WHERE service = ? AND file = ?))
        GROUP BY person_id ORDER BY MIN(pr), MIN(part), person_id
    """, (*EVIDENCE, service, number, service, file))]


def open_questions(db):
    """Questions without an answer that still matter, with the best person to ask."""
    found = []
    for id_, kind, service, number, about in db.execute(
            "SELECT id, kind, service, pr, about FROM questions WHERE result IS NULL ORDER BY id").fetchall():
        question = {"id": id_, "kind": kind, "service": service, "pr": number, "about": about}
        if kind == "team":
            row = db.execute("SELECT team, status, registered_owner FROM ownership "
                             "JOIN services ON services.id = service WHERE service = ?",
                             (service,)).fetchone()
            if row is None or row[1] not in ("decided", "needs_manager"):
                continue  # settled in the meantime
            question.update(team=row[0], record=row[2], ask=manager_to_ask(db, row[0]))
        else:
            row = db.execute("""
                SELECT reasons.source, title FROM reasons JOIN pull_requests
                ON pull_requests.service = reasons.service AND number = pr
                WHERE reasons.service = ? AND pr = ?
            """, (service, number)).fetchone()
            people = who_understands(db, service, number, about)
            if row is None or row[0] or not people:
                continue
            question.update(title=row[1], ask=people[0], people=people)
        found.append(question)
    return found


def may_answer(db, question, person):
    if question["kind"] == "team":
        return question["ask"] == person or (
            question["team"] is not None and may_speak_for(db, person, question["team"]))
    return person in question["people"]


def answer(db, id_, person, text):
    """Save one answer. An empty text skips the question. The caller decides again afterwards.

    For a team: yes, no, or the name of the responsible team. For a reason: the reason itself.
    """
    question = next((q for q in open_questions(db) if q["id"] == id_), None)
    if question is None:
        raise NotAllowed("This question is already closed.")
    if not may_answer(db, question, person):
        raise NotAllowed(f"{person} cannot answer this question.")
    text = " ".join(text.split())
    if len(text) > LONGEST:
        raise NotAllowed(f"Please use at most {LONGEST} characters.")

    if text and question["kind"] == "team":
        service, said = question["service"], text.lower()
        if said in ("yes", "y"):
            record(db, service, "confirm", person)
        elif said in ("no", "n"):
            record(db, service, "not_ours", person)
        else:
            teams = {team.lower(): team for team, in db.execute(
                "SELECT DISTINCT team FROM people WHERE active = 1 AND team IS NOT NULL")}
            if said not in teams:
                raise NotAllowed(f"There is no team called {text}.")
            record(db, service, "assign", person, teams[said])
    db.execute("UPDATE questions SET result = ?, answer = ?, person_id = ?, date = ? WHERE id = ?",
               ("answered" if text else "skipped", text or None, person, str(date.today()), id_))
    db.commit()


def told_reasons(db):
    """{(service, pull request): (who, date, text)} from the setup."""
    return {(service, number): (f"setup: {name or who}", day, text)
            for service, number, name, who, day, text in db.execute("""
                SELECT service, pr, name, person_id, date, answer FROM questions
                LEFT JOIN people ON people.id = person_id
                WHERE kind = 'reason' AND result = 'answered'
            """)}
