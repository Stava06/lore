"""Decide what each person did in a pull request, not just that they took part.

Only clear cases are decided here. The rest are stored as "unclear" for the AI.
"""

from lore.collect import pr_number, read_json
from lore.repos import git

SHORT_COMMENT = 3  # "Looks good" has two words


def added_lines(repo, commit):
    """Count added lines, ignoring lines that only moved sideways."""
    rows = git(repo, "show", "-w", "--numstat", "--format=", commit).splitlines()
    return sum(int(row.split("\t")[0]) for row in rows if row[0] != "-")


def adds_a_file(repo, commit):
    return bool(git(repo, "show", "--diff-filter=A", "--name-only", "--format=", commit).strip())


def classify_author(repo, commit, migrations):
    """Return (kind, reason)."""
    for name, commits in migrations.items():
        if commits[0] == (repo.name, commit):
            return "introduced", f"first service in: {name}"
        if (repo.name, commit) in commits:
            return "extended", f"another service in: {name}"
    if added_lines(repo, commit) == 0:
        return "cleaned_up", "only removed lines"
    if adds_a_file(repo, commit):
        return "introduced", "added a new file"
    return "unclear", None


def classify_reviewer(comments):
    if all(len(comment.split()) <= SHORT_COMMENT for comment in comments):
        return "approved_only", "no detailed comment"
    return "unclear", None


def load_migrations(db):
    """Return the commits of every migration, oldest first."""
    dates = {(service, commit): date for service, commit, date in
             db.execute("SELECT service, hash, date FROM commits")}
    return {
        name: sorted((tuple(item.split("@")) for item in evidence.split(", ")), key=dates.get)
        for name, evidence in db.execute("SELECT name, evidence FROM topics")
    }


def classify_all(db, source):
    migrations = load_migrations(db)
    commits = {(service, pr_number(title)): commit for service, title, commit in
               db.execute("SELECT service, title, hash FROM commits")}

    for pr in read_json(source / "pull_requests.json"):
        key = (pr["service"], pr["number"])
        repo = source / "repos" / pr["service"]
        kind, reason = "unclear", None
        if key in commits:
            kind, reason = classify_author(repo, commits[key], migrations)
        rows = [(pr["author"], "author", kind, reason)]

        comments = {who: [] for who in pr["approved_by"]}
        for review in pr["reviews"]:
            comments.setdefault(review["by"], []).append(review["comment"])
        for who, texts in comments.items():
            rows.append((who, "reviewer", *classify_reviewer(texts)))

        for row in rows:
            db.execute("INSERT INTO involvement VALUES (?, ?, ?, ?, ?, ?, 'rules')", (*key, *row))
    db.commit()
