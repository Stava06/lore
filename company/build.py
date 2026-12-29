"""Build the fictional company from the YAML files in this folder.

Everything Lore may read is written to build/. The answers stay here.

    uv run python company/build.py
    uv run python company/build.py --saved    # and let Lore read it without the local model
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

COMPANY = Path(__file__).parent
BUILD = COMPANY.parent / "build"
REPOS = BUILD / "repos"


# --- Reading the story files ---


def without_truth(data):
    """Remove every "truth" section, at any depth."""
    if isinstance(data, dict):
        return {k: without_truth(v) for k, v in data.items() if k != "truth"}
    if isinstance(data, list):
        return [without_truth(item) for item in data]
    return data


def load(path):
    return without_truth(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_stories():
    return [load(path) for path in sorted((COMPANY / "stories").glob("*.yaml"))]


def collect(stories, name):
    return [item for story in stories for item in story.get(name, [])]


def collect_pull_requests(stories):
    pull_requests = [
        {"service": story.get("service"), **pr}
        for story in stories
        for pr in story["pull_requests"]
    ]
    return sorted(pull_requests, key=lambda pr: pr["date"])


# --- Git repositories ---


def git(repo, *args, env=None):
    # Ignore the personal Git settings of whoever runs the script.
    clean = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
    subprocess.run(["git", *args], cwd=repo, env={**clean, **(env or {})}, check=True)


def commit(repo, files, message, name, email, date):
    for filename, text in files.items():
        (repo / filename).write_text(text, encoding="utf-8")
    when = f"{date}T10:00:00+0000"
    git(repo, "add", ".")
    git(
        repo, "commit", "--quiet", "-m", message,
        env={
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
            "GIT_COMMITTER_DATE": when,
        },
    )


def calls_to(needs):
    """The code that calls other services. It is there from the first version."""
    names = {need["service"]: need["service"].removesuffix("-api").upper() for need in needs}
    return "from http_client import get\n\n" + "".join(
        f'{name} = "http://{service}"\n' for service, name in names.items()) + "".join(
        f'\n\ndef {need["ask"]}(customer):\n    return get(f"{{{names[need["service"]]}}}{need["path"]}/{{customer}}")\n'
        for need in needs)


def build_repo(service, pull_requests, people, config="auth: legacy-auth\n"):
    repo = REPOS / service["id"]
    repo.mkdir(parents=True)
    git(repo, "init", "--quiet", "--initial-branch=main")

    creator = people[service["created"]["by"]]
    first_files = {"README.md": f"{service['does']}\n", "config.yaml": config}
    if service.get("needs"):
        first_files["clients.py"] = calls_to(service["needs"])
    commit(repo, first_files, "Initial version",
           creator["name"], creator["email"], service["created"]["date"])

    for pr in pull_requests:
        author = people[pr["author"]]
        message = f"{pr['title']} (#{pr['number']})\n\n{pr['description']}"
        commit(repo, pr["files"], message,
               author["name"], pr.get("git_email", author["email"]), pr["date"])


# --- What the other systems would return ---
# Fields are chosen by name, so an answer cannot slip through.


def pick(items, *fields):
    return [{field: item[field] for field in fields} for item in items]


def hr_records(people):
    """HR knows the current team only. It does not know Git emails or past teams."""
    manager_of = {team: p["id"] for p in people for team in p.get("manages", [])}
    records = []
    for person in people:
        team = person["teams"][-1]["team"] if person["active"] else None
        records.append({
            **pick([person], "id", "name", "email", "role", "active")[0],
            "team": team,
            "manager": manager_of.get(team),
        })
    return records


def write_json(name, data):
    # default=str turns dates into text, because JSON has no date type.
    text = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    (BUILD / name).write_text(text + "\n", encoding="utf-8")


def write_sources(data):
    write_json("pull_requests.json", pick(
        data["pull_requests"], "service", "number", "date", "author", "title",
        "description", "ticket", "approved_by", "reviews"))
    write_json("tickets.json", pick(
        data["tickets"], "id", "team", "created", "requested_by", "title", "description"))
    write_json("documents.json", pick(data["documents"], "title", "last_updated", "text"))
    write_json("slack.json", pick(data["slack"], "date", "channel", "messages"))
    write_json("access.json", data["access"])
    write_json("services.json", pick(data["services"], "id", "does", "registered_owner"))
    write_json("hr.json", hr_records(data["people"]))


def main():
    people = load(COMPANY / "people.yaml")
    services = load(COMPANY / "services.yaml")
    stories = load_stories()
    pull_requests = collect_pull_requests(stories)
    people_by_id = {person["id"]: person for person in people}

    if REPOS.exists():
        shutil.rmtree(REPOS)
    for service in services:
        own = [pr for pr in pull_requests if pr["service"] == service["id"]]
        build_repo(service, own, people_by_id)

    write_sources({
        "people": people, "services": services, "pull_requests": pull_requests,
        "tickets": collect(stories, "tickets"),
        "documents": collect(stories, "documents"),
        "slack": collect(stories, "slack"),
        "access": {role: ids for story in stories
                   for role, ids in story.get("access", {}).items()},
    })
    print(f"Built {len(services)} repositories and {len(pull_requests)} pull requests in {BUILD}")


if __name__ == "__main__":
    main()
    if "--saved" in sys.argv:
        from saved import use_saved_answers

        from lore.pipeline import prepare
        use_saved_answers()
        prepare(BUILD)[0].close()
        print("Lore has read the company, with answers that the local model gave earlier.")
