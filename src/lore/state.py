import subprocess

import yaml

# How to see in the code whether a service has moved. A person defined this.
TOPIC = "keycloak-migration"
FILE = "config.yaml"
KEY = "auth"
RESULTS = {"keycloak": "moved", "legacy-auth": "not_moved"}


def git(repo, *args):
    """Return the output, or None when Git cannot answer."""
    if not repo.is_dir():
        return None
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def check_service(repo):
    """Return (result, source). Anything unexpected is "unknown", not "not_moved"."""
    text = git(repo, "show", f"HEAD:{FILE}")
    if text is None:
        return "unknown", None

    source = f"{repo.name}/{FILE}@{git(repo, 'rev-parse', '--short', 'HEAD').strip()}"
    try:
        value = yaml.safe_load(text)[KEY]
    except (yaml.YAMLError, KeyError, TypeError):
        return "unknown", source
    return RESULTS.get(str(value), "unknown"), source


def check_all(db, repos):
    for (service,) in db.execute("SELECT id FROM services ORDER BY id").fetchall():
        result, source = check_service(repos / service)
        db.execute("INSERT INTO state VALUES (?, ?, ?, ?)", (TOPIC, service, result, source))
    db.commit()
