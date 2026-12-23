import subprocess

import yaml


def load_topics(path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) or []


def git(repo, *args):
    """Return the output, or None when Git cannot answer."""
    if not repo.is_dir():
        return None
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def check_service(repo, topic):
    """Return (result, source). Anything unexpected is "unknown"."""
    text = git(repo, "show", f"HEAD:{topic['file']}")
    if text is None:
        return "unknown", None

    commit = git(repo, "rev-parse", "--short", "HEAD").strip()
    source = f"{repo.name}/{topic['file']}@{commit}"
    try:
        value = yaml.safe_load(text)[topic["key"]]
    except (yaml.YAMLError, KeyError, TypeError):
        return "unknown", source
    if not isinstance(value, (str, bool, int)):
        return "unknown", source
    return topic["values"].get(value, "unknown"), source


def check_all(db, repos, topics):
    services = [row[0] for row in db.execute("SELECT id FROM services ORDER BY id")]
    for topic in topics:
        for service in services:
            result, source = check_service(repos / service, topic)
            db.execute("INSERT INTO state VALUES (?, ?, ?, ?)",
                       (topic["id"], service, result, source))
    db.commit()
