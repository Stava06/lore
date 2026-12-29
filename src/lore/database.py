import sqlite3

SCHEMA = """
DROP TABLE IF EXISTS people;
DROP TABLE IF EXISTS commits;
DROP TABLE IF EXISTS services;
DROP TABLE IF EXISTS pull_requests;
DROP TABLE IF EXISTS changed_files;
DROP TABLE IF EXISTS setting_changes;
DROP TABLE IF EXISTS topics;
DROP TABLE IF EXISTS state;
DROP TABLE IF EXISTS involvement;
DROP TABLE IF EXISTS ownership;
DROP TABLE IF EXISTS statements;
DROP TABLE IF EXISTS personal;
DROP TABLE IF EXISTS reasons;
DROP TABLE IF EXISTS files_today;
DROP TABLE IF EXISTS settings_today;
DROP TABLE IF EXISTS links;
DROP TABLE IF EXISTS collected;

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

CREATE TABLE services (
    id TEXT PRIMARY KEY,
    does TEXT,
    registered_owner TEXT
);

CREATE TABLE pull_requests (
    service TEXT,
    number INTEGER,
    date TEXT,
    title TEXT,
    description TEXT,
    ticket TEXT,
    ticket_title TEXT,
    change TEXT,      -- the code change
    text TEXT         -- everything above, the ticket and the review comments, for searching
);

CREATE TABLE changed_files (
    service TEXT,
    pr INTEGER,
    file TEXT
);

CREATE TABLE setting_changes (
    service TEXT,
    hash TEXT,
    file TEXT,
    key TEXT,
    old_value TEXT,
    new_value TEXT
);

-- Which service needs which, with one line of code that proves it.
CREATE TABLE links (
    service TEXT,
    needs TEXT,
    kind TEXT,        -- call, start, import or event, see links.py
    event TEXT,       -- the name of the event, or empty
    line TEXT,        -- for example orders/app/main.py:12. A Compose file can be outside the service
    text TEXT,
    times INTEGER     -- how many lines need it
);

-- What the newest merged code looks like, so that an answer does not need Git.
CREATE TABLE files_today (
    service TEXT,
    file TEXT
);

CREATE TABLE settings_today (
    service TEXT,
    file TEXT,
    key TEXT,
    value TEXT
);

CREATE TABLE topics (
    name TEXT,
    file TEXT,
    key TEXT,
    old_value TEXT,
    new_value TEXT,
    ticket TEXT,
    evidence TEXT     -- the changes that made Lore notice it
);

CREATE TABLE state (
    topic INTEGER,    -- rowid in topics
    service TEXT,
    result TEXT,      -- moved, not_moved or unknown
    source TEXT       -- the file and commit that were checked
);

CREATE TABLE involvement (
    service TEXT,
    pr INTEGER,
    person_id TEXT,
    part TEXT,        -- author or reviewer
    kind TEXT,        -- what they did, or unclear
    reason TEXT,      -- why Lore decided this
    decided_by TEXT   -- rules, or the name of the model
);

CREATE TABLE ownership (
    service TEXT PRIMARY KEY,
    team TEXT,        -- with needs_manager: who to start with, if anyone
    status TEXT,      -- registered, decided, stated, needs_manager or confirmed
    evidence TEXT,    -- JSON: kind of evidence, team, pull requests
    ask TEXT,         -- the manager who should settle it
    confirmed_by TEXT -- who settled it, and when
);

CREATE TABLE statements (
    service TEXT,
    team TEXT,
    kind TEXT,        -- states, suggests or denies
    person_id TEXT,
    date TEXT,
    channel TEXT,
    quote TEXT,
    counts INTEGER    -- 1 when it may change the decision
);

CREATE TABLE personal (
    service TEXT,
    person_id TEXT,
    kind TEXT,        -- stopped or started: what the person said about being responsible
    date TEXT,
    channel TEXT,
    quote TEXT
);

CREATE TABLE reasons (
    service TEXT,
    pr INTEGER,
    about TEXT,       -- the setting or file that made Lore look for a reason
    source TEXT,      -- where the reason is written, or empty when it was not found
    date TEXT,
    quote TEXT,
    steps TEXT        -- JSON: how Lore searched
);

-- Written last. If the sources still have these fingerprints, nothing is collected again.
CREATE TABLE collected (
    sources TEXT,     -- fingerprint of the sources
    code TEXT,        -- fingerprint of Lore's own code
    snapshot TEXT,    -- JSON: the main conclusions, to compare with the next update
    time TEXT
);

-- Kept between runs. What changed from one update to the next.
CREATE TABLE IF NOT EXISTS noticed (
    id INTEGER PRIMARY KEY,
    time TEXT,
    text TEXT
);

-- Kept between runs. What Git said about commits, which never change.
CREATE TABLE IF NOT EXISTS git_answers (
    repo TEXT,
    args TEXT,
    output TEXT,
    PRIMARY KEY (repo, args)
);

-- Kept between runs. What people said about ownership decisions.
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    service TEXT,
    action TEXT,      -- confirm, not_ours or assign
    team TEXT,
    person_id TEXT,
    date TEXT
);

-- Kept between runs. The setup happens once.
CREATE TABLE IF NOT EXISTS setup (
    started TEXT
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    kind TEXT,        -- team or reason
    service TEXT,
    pr INTEGER,
    about TEXT,
    result TEXT,      -- answered or skipped; empty while it is open
    answer TEXT,
    person_id TEXT,
    date TEXT
);

-- Kept between runs, so the model is not asked the same thing twice.
CREATE TABLE IF NOT EXISTS model_answers (
    key TEXT PRIMARY KEY,
    kind TEXT,
    reason TEXT
);
"""


def create(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db
