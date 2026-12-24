"""Remember what people said about an ownership decision. People win over Lore."""

from datetime import date


class NotAllowed(Exception):
    pass


def may_speak_for(db, person, team):
    """A member of the team, or its manager."""
    row = db.execute("""
        SELECT 1 FROM people WHERE active = 1 AND team = ?2
        AND (id = ?1 OR manager = ?1)
    """, (person, team)).fetchone()
    return row is not None


def manages(db, person, team):
    row = db.execute("SELECT 1 FROM people WHERE active = 1 AND team = ? AND manager = ?",
                     (team, person)).fetchone()
    return row is not None


def record(db, service, action, person, team=None):
    """Save one answer: confirm, not_ours, or assign (managers only)."""
    row = db.execute("SELECT team FROM ownership WHERE service = ?", (service,)).fetchone()
    if row is None:
        raise NotAllowed(f"There is no service called {service}.")
    if not db.execute("SELECT 1 FROM people WHERE id = ? AND active = 1", (person,)).fetchone():
        raise NotAllowed(f"{person} does not work here.")

    if action == "assign":
        if not manages(db, person, team):
            raise NotAllowed(f"Only the manager of {team} can assign a service to it.")
    else:
        team = row[0]
        if team is None or not may_speak_for(db, person, team):
            raise NotAllowed(f"Only {team or 'the named team'} or its manager can answer this.")

    db.execute("INSERT INTO corrections (service, action, team, person_id, date) "
               "VALUES (?, ?, ?, ?, ?)", (service, action, team, person, str(date.today())))
    db.commit()


def what_people_said(db, service):
    """Return (settled, refused): the team and who settled it, and teams that said no."""
    settled, refused = None, set()
    for action, team, person, day in db.execute("""
        SELECT action, team, person_id, date FROM corrections WHERE service = ? ORDER BY id
    """, (service,)):
        if action == "not_ours":
            refused.add(team)
            if settled and settled[0] == team:
                settled = None
        else:
            refused.discard(team)
            settled = (team, f"{person} on {day}")
    return settled, refused
