from lore.repos import files_of, git, merged, read_settings


def check_service(repo, file, key, old, new):
    """Return (result, source). Anything unexpected is "unknown"."""
    newest = merged(repo)
    settings = read_settings(repo, newest, file)
    if settings is None:
        return "unknown", None

    commit = git(repo, "rev-parse", "--short", newest).strip()
    result = {new: "moved", old: "not_moved"}.get(settings.get(key), "unknown")
    return result, f"{repo.name}/{file}@{commit}"


def remember_today(db, repos):
    """Save the files and settings of the newest merged code."""
    for service, in db.execute("SELECT id FROM services").fetchall():
        db.executemany("INSERT INTO files_today VALUES (?, ?)",
                       [(service, file) for file in files_of(repos / service).splitlines()])
    for service, file in db.execute("SELECT DISTINCT service, file FROM setting_changes").fetchall():
        repo = repos / service
        db.executemany("INSERT INTO settings_today VALUES (?, ?, ?, ?)", [
            (service, file, key, value)
            for key, value in (read_settings(repo, merged(repo), file) or {}).items()])


def check_all(db, repos):
    services = [row[0] for row in db.execute("SELECT id FROM services ORDER BY id")]
    topics = db.execute(
        "SELECT rowid, file, key, old_value, new_value FROM topics").fetchall()
    for topic, *rule in topics:
        for service in services:
            result, source = check_service(repos / service, *rule)
            db.execute("INSERT INTO state VALUES (?, ?, ?, ?)", (topic, service, result, source))
    db.commit()
