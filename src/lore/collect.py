import json
import re
import subprocess

from lore.repos import git, merged


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_commits(repo):
    output = subprocess.run(
        ["git", "log", "--reverse", "--date=short", "--format=%h%x1f%ad%x1f%ae%x1f%s", merged(repo)],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout
    return [line.split("\x1f") for line in output.splitlines()]


def pr_number(title):
    match = re.search(r"\(#(\d+)\)$", title)
    return int(match[1]) if match else None


def find_person(service, email, title, people_by_email, pr_authors):
    if email in people_by_email:
        return people_by_email[email], "hr_email"

    author = pr_authors.get((service, pr_number(title)))
    if author:
        return author, "pull_request"

    return None, None


def collect(db, source):
    people = read_json(source / "hr.json")
    pull_requests = read_json(source / "pull_requests.json")

    db.executemany(
        "INSERT INTO people VALUES (:id, :name, :email, :role, :active, :team, :manager)",
        people,
    )
    db.executemany(
        "INSERT INTO services VALUES (:id, :does, :registered_owner)",
        read_json(source / "services.json"),
    )

    people_by_email = {person["email"]: person["id"] for person in people}
    pr_authors = {(pr["service"], pr["number"]): pr["author"] for pr in pull_requests}

    for repo in sorted((source / "repos").iterdir()):
        for hash_, date, email, title in read_commits(repo):
            person, linked_by = find_person(
                repo.name, email, title, people_by_email, pr_authors)
            db.execute(
                "INSERT INTO commits VALUES (?, ?, ?, ?, ?, ?, ?)",
                (repo.name, hash_, date, email, title, person, linked_by),
            )
    collect_pull_requests(db, source, pull_requests)
    collect_changed_files(db, source)
    db.commit()


def collect_changed_files(db, source):
    for repo in sorted((source / "repos").iterdir()):
        number = None
        log = git(repo, "-c", "core.quotepath=off", "log", "--no-renames", "--name-only",
                  "--format=%x1f%s", merged(repo)) or ""
        for line in log.splitlines():
            if line.startswith("\x1f"):
                number = pr_number(line)
            elif line and number:
                db.execute("INSERT INTO changed_files VALUES (?, ?, ?)", (repo.name, number, line))


def collect_pull_requests(db, source, pull_requests):
    tickets = {ticket["id"]: ticket for ticket in read_json(source / "tickets.json")}
    commits = {(service, pr_number(title)): commit for service, title, commit in
               db.execute("SELECT service, title, hash FROM commits")}
    for pr in pull_requests:
        key = (pr["service"], pr["number"])
        change = ""
        if key in commits:
            change = git(source / "repos" / pr["service"], "show", "-w", "--format=", commits[key]) or ""
        ticket = tickets.get(pr["ticket"], {})
        row = [*key, pr.get("date"), pr.get("title", ""), pr.get("description", ""),
               pr["ticket"], ticket.get("title"), change]
        comments = [review["comment"] for review in pr.get("reviews", [])]
        text = " ".join(str(value) for value in [*row, ticket.get("description"), *comments]
                        if value).lower()
        db.execute("INSERT INTO pull_requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (*row, text))
