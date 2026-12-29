"""Everything Lore does before it can answer, in order."""

import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from lore.changes import differences, snapshot
from lore.classify import classify_all
from lore.collect import collect, read_json
from lore.database import create
from lore.detect import detect_topics
from lore.gaps import fill_gaps, use_what_people_told
from lore.links import find_links
from lore.ownership import decide_all
from lore.personal import read_personal
from lore.repos import merged, remember_commits
from lore.slack import EVERY, SlackProblem, read_when_due
from lore.state import check_all, remember_today
from lore.statements import read_statements
from lore.understand import understand_all


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sources_version(source):
    """Change when any source changes."""
    found = hashlib.sha256()
    for file in sorted(source.glob("*.json")):
        found.update(f"{file.name}\n".encode() + file.read_bytes())
    for repo in sorted((source / "repos").iterdir()):
        found.update(f"{repo.name} {merged(repo)}\n".encode())
    return found.hexdigest()


def code_version():
    """Change when Lore itself changes."""
    found = hashlib.sha256(b"the code that is running")
    for file in sorted(Path(__file__).parent.glob("*.py")):
        found.update(f"{file.name}\n".encode() + file.read_bytes())
    return found.hexdigest()


# Read once, at the start. The files may change while an older Lore is still running,
# and it must not sign its work with the name of the new version.
RUNNING = code_version()


def last_update(path):
    """Return (sources, code, snapshot) of the saved database, or None."""
    if not path.exists():
        return None
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT sources, code, snapshot FROM collected").fetchone()
    except sqlite3.OperationalError:  # built by an older version of Lore
        return None
    finally:
        db.close()


@contextmanager
def only_one_writer(source):
    """Updates and corrections wait for each other, also between processes."""
    with open(source / "lore.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def prepare(source):
    """Return (db, model_ready). Without the model, some cases stay unclear."""
    saved = last_update(source / "lore.db")
    if up_to_date(saved, source):
        return sqlite3.connect(source / "lore.db"), True
    with only_one_writer(source):
        return update(source)


def up_to_date(saved, source):
    """Was the database made from these sources by this code? Some answers of the model may still come later."""
    return bool(saved) and saved[0] == sources_version(source) and saved[1].split(",")[0] == RUNNING


def answers_to_come(path):
    """How many questions about code still wait for the model."""
    saved = last_update(path)
    return int(saved[1].partition(",")[2] or 0) if saved else 0


def prepare_to_answer(source):
    """Like prepare(), but answer from what Lore learned before when it cannot read its sources.

    Return (db, model_ready, problem). The problem is None when everything is up to date.
    """
    try:
        return *prepare(source), None
    except (OSError, ValueError, sqlite3.Error) as problem:
        saved = last_update(source / "lore.db")
        if not saved or saved[1].split(",")[0] != RUNNING:  # nothing that this version of Lore can read
            raise
        return sqlite3.connect(source / "lore.db"), True, str(problem)


def check_history(path, source):
    """Stop before a missing Git history looks like code that was removed."""
    services = {repo.name for repo in (source / "repos").iterdir()}
    if last_update(path):  # a service that left the company's list may also lose its history
        listed = {service["id"] for service in read_json(source / "services.json")}
        with closing(sqlite3.connect(path)) as db:
            services |= listed & {service for service, in db.execute("SELECT service FROM commits")}
    missing = sorted(service for service in services if not merged(source / "repos" / service))
    if missing:
        raise FileNotFoundError(f"The Git history is missing: {', '.join(missing)}")


def update(source):
    """Bring the database up to date. Call it only inside only_one_writer."""
    path, version = source / "lore.db", sources_version(source)
    saved = last_update(path)
    if up_to_date(saved, source):  # someone else updated it while we waited
        return sqlite3.connect(path), True

    check_history(path, source)
    # Work on a copy, so whoever reads in the meantime sees the previous full answer.
    draft = source / "lore.db.next"
    # A new file each time. An older Lore that got stuck may still hold a lock on the last one.
    for old in (draft, source / "lore.db.next-journal"):
        old.unlink(missing_ok=True)
    if path.exists():
        shutil.copyfile(path, draft)
    # Closed also when the update fails, or the lock would stay as long as this program runs.
    with closing(create(draft)) as db, remember_commits(db):
        model_ready, waiting = analyze(db, source)
        if model_ready:  # otherwise try again next time
            # A change in Lore itself is not news about the company.
            # Neither is another answer about old code. So both must have been read equally far.
            code = f"{RUNNING},{waiting}" if waiting else RUNNING
            before = json.loads(saved[2]) if saved and saved[1] == code else None
            db.execute("INSERT INTO collected VALUES (?, ?, ?, ?)", (version, code, None, now()))
            notice_changes(db, source, before)
        db.commit()
    os.replace(draft, path)
    return sqlite3.connect(path), model_ready


def notice_changes(db, source, before):
    """Save what is different from before, and remember the present for next time."""
    after = snapshot(db, source)
    if before is not None:
        db.executemany("INSERT INTO noticed (time, text) VALUES (?, ?)",
                       [(now(), text) for text in differences(before, after)])
    db.execute("UPDATE collected SET snapshot = ?", (json.dumps(after),))
    db.commit()


def after_a_correction(db, source):
    """Decide again, and notice what the correction or the setup changed."""
    decide_all(db, source)
    use_what_people_told(db)
    saved = db.execute("SELECT snapshot FROM collected").fetchone()
    if saved:  # missing when the model was not available
        notice_changes(db, source, json.loads(saved[0]))


def analyze(db, source):
    """Return (whether the model was there, how many of its answers come later)."""
    collect(db, source)
    detect_topics(db, source)
    remember_today(db, source / "repos")
    check_all(db, source / "repos")
    find_links(db, source / "repos")
    classify_all(db, source)
    later = []
    model_ready = (understand_all(db, source, later=later) and read_statements(db, source)
                   and read_personal(db, source)
                   and fill_gaps(db, source, later=later))
    decide_all(db, source)
    return model_ready, len(later)


def watch(source, notice, every=5, keep_going=lambda: True, shared=True, slack_every=EVERY):
    """Update after every merge and new Slack messages, and pass each noticed change to notice().

    shared: another Lore may use the same database, so stop when the code is newer than this one.

    Today this looks for new commits. A GitHub webhook can call prepare() instead.
    """
    last = None
    while keep_going():
        wait = every
        if shared and code_version() != RUNNING:
            notice(now(), "Lore itself was updated. Start it again to continue.")
            return
        try:
            read_when_due(source, slack_every)
        except (SlackProblem, OSError, ValueError) as problem:
            notice(now(), f"Slack was not read, will try again: {problem}")
        try:
            db, model_ready = prepare(source)
            if not model_ready:
                wait = max(every, 60)  # everything is read again, so do not hurry
            newest = db.execute("SELECT COALESCE(MAX(id), 0) FROM noticed").fetchone()[0]
            if last is not None:
                for time_, text in db.execute(
                        "SELECT time, text FROM noticed WHERE id > ? ORDER BY id", (last,)):
                    notice(time_, text)
            last = newest
            db.close()
        except (OSError, ValueError, sqlite3.Error) as problem:
            # A file may be half written. Try again next time.
            notice(now(), f"Update failed, will try again: {problem}")
        time.sleep(every)
        until = time.monotonic() + wait - every
        while time.monotonic() < until and keep_going():  # a long wait must not hold back whoever stops it
            time.sleep(1)
