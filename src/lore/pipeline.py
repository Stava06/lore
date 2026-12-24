"""Everything Lore does before it can answer, in order."""

import hashlib
import sqlite3
from pathlib import Path

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.ownership import decide_all
from lore.repos import git
from lore.state import check_all
from lore.statements import read_statements
from lore.understand import understand_all


def fingerprint(source):
    """Change when any source changes, or when Lore's own code does."""
    found = hashlib.sha256()
    for file in [*sorted(source.glob("*.json")), *sorted(Path(__file__).parent.glob("*.py"))]:
        found.update(f"{file.name}\n".encode() + file.read_bytes())
    for repo in sorted((source / "repos").iterdir()):
        found.update(f"{repo.name} {git(repo, 'rev-parse', 'HEAD')}\n".encode())
    return found.hexdigest()


def open_if_current(path, version):
    """Return the saved database, or None if something changed since it was built."""
    if not path.exists():
        return None
    db = sqlite3.connect(path)
    try:
        saved = db.execute("SELECT fingerprint FROM collected").fetchone()
    except sqlite3.OperationalError:  # built before this table existed
        saved = None
    if saved == (version,):
        return db
    db.close()
    return None


def prepare(source):
    """Return (db, model_ready). Without the model, some cases stay unclear."""
    path, version = source / "lore.db", fingerprint(source)
    db = open_if_current(path, version)
    if db:
        return db, True

    db = create(path)
    collect(db, source)
    detect_topics(db, source)
    check_all(db, source / "repos")
    classify_all(db, source)
    model_ready = understand_all(db, source) and read_statements(db, source)
    decide_all(db, source)
    if model_ready:  # otherwise try again next time
        db.execute("INSERT INTO collected VALUES (?)", (version,))
        db.commit()
    return db, model_ready
