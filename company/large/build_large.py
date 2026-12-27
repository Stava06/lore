"""Build the large fictional company into build-large/.

    uv run python company/large/build_large.py
"""

import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yaml

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import build as company  # noqa: E402
from generate import Generator, team_on  # noqa: E402

BUILD = HERE.parent.parent / "build-large"
CREATED = date(2024, 6, 3)


def read(name):
    return yaml.safe_load((HERE / name).read_text(encoding="utf-8"))


def read_team(text):
    team, days = text.split(" ")
    start, end = days.split("..")
    found = {"team": team, "from": date.fromisoformat(start)}
    return {**found, "to": date.fromisoformat(end)} if end else found


def read_people():
    people = read("people.yaml")
    for person in people:
        person["email"] = f"{person['id']}@northstar.example"
        person["teams"] = [read_team(text) for text in person["teams"]]
        person["active"] = "to" not in person["teams"][-1]
    return people


def first_settings(service):
    settings = {"timeout": 30}
    if "queue" in service:
        settings["queue"] = service["queue"]
    if "store" in service:
        settings["store"] = service["store"]
    if service["id"] == "webhooks-api":
        settings["max_attempts"] = 10
    return settings


def finish(services, pull_requests):
    """Number the pull requests by date, and turn settings into files."""
    for service in services:
        settings = first_settings(service)
        own = [pr for pr in pull_requests if pr["service"] == service["id"]]
        for number, pr in enumerate(sorted(own, key=lambda pr: pr["date"]), start=1):
            pr["number"] = number
            pr["approved_by"] = [review["by"] for review in pr["reviews"]]
            pr["files"] = dict(pr.get("files", {}))
            if pr.get("settings"):
                settings.update(pr["settings"])
                pr["files"]["config.yaml"] = yaml.safe_dump(settings)


def create():
    """Return the whole company as data."""
    people, services, stories = read_people(), read("services.yaml"), read("stories.yaml")
    generator = Generator(people, services)
    for service in services:
        generator.everyday(service)
        maker = next(p for p in generator.developers if team_on(p, CREATED) == service["team"])
        service["created"] = {"by": maker["id"], "date": CREATED}
        service["registered_owner"] = service.get("registered", service["team"])

    pull_requests = [*stories["pull_requests"], *generator.pull_requests]
    finish(services, pull_requests)
    pull_requests.sort(key=lambda pr: (pr["date"], pr["service"], pr["number"]))
    return {
        "people": people, "services": services, "pull_requests": pull_requests,
        "tickets": sorted([*stories["tickets"], *generator.tickets],
                          key=lambda t: (t["created"], t["id"])),
        "documents": sorted([*stories["documents"], *generator.documents()],
                            key=lambda d: d["title"]),
        "slack": sorted([*stories["slack"], *generator.slack(200)], key=lambda s: s["date"]),
        "access": stories["access"],
    }


def main():
    data = create()
    company.BUILD, company.REPOS = BUILD, BUILD / "repos"
    if company.REPOS.exists():
        shutil.rmtree(company.REPOS)
    people = {person["id"]: person for person in data["people"]}

    def build(service):
        own = [pr for pr in data["pull_requests"] if pr["service"] == service["id"]]
        company.build_repo(service, own, people, yaml.safe_dump(first_settings(service)))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(build, data["services"]))
    company.write_sources(data)
    print(f"Built {len(data['services'])} repositories and "
          f"{len(data['pull_requests'])} pull requests in {BUILD}")


if __name__ == "__main__":
    main()
