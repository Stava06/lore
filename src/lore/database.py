import sqlite3

SCHEMA = """
DROP TABLE IF EXISTS people;
DROP TABLE IF EXISTS commits;

CREATE TABLE people (
    id TEXT PRIMARY KEY,
    name TEXT,
    email TEXT,
    role TEXT,
    active INTEGER,
    team TEXT,
    manager TEXT
);

CREATE TABLE commits (
    service TEXT,
    hash TEXT,
    date TEXT,
    email TEXT,
    title TEXT,
    person_id TEXT,   -- empty when we do not know who it is
    linked_by TEXT    -- how we know: hr_email or pull_request
);
"""


def create(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db
