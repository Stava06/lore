"""Import a real GitHub project, so that Lore can read it like a company.

    uv run python sources/github.py owner/name --prs 500 --into build-github
    uv run python sources/github.py owner/name --into build-github --update    # only what is new
    LORE_SOURCE=build-github/lore uv run lore owners

It only reads from GitHub, through `gh`. The output folder has two parts:

    download/   what GitHub returned. It holds the answer key, and Lore never reads it
    lore/       what Lore reads: the same files as in build/

docs/open-source.md explains the choices.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from declared import declared_services

PAGE = 25           # commits in one request
TRIES = 5           # for one request
MOST_NEW = 40       # pages in one update
DEEPEST = 3         # ggml/src/ggml-cuda is three folders deep
AREA_SHARE = 0.02   # a folder with this share of the pull requests is an area of its own
MAX_TEXT = 3000     # characters of a description or an issue. The model can read only so much
MAX_COMMENT = 1000
TOP = "top-level-files"
NOTHING = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # what Git calls a folder without files
OUTSIDE = "Changes outside the imported pull requests"

QUERY = """
query($owner: String!, $name: String!, $after: String) {
  rateLimit { remaining resetAt }
  repository(owner: $owner, name: $name) { defaultBranchRef { target { ... on Commit {
    history(first: %d, after: $after) {
      pageInfo { endCursor hasNextPage }
      nodes { oid associatedPullRequests(first: 2) { nodes {
        number title body mergedAt mergeCommit { oid } author { __typename login }
        closingIssuesReferences(first: 1) { nodes { number title body createdAt author { login } } }
        reviews(first: 50) { totalCount nodes {
          state body author { __typename login }
          comments(first: 30) { totalCount nodes { path body } }
        } }
      } } }
    }
  } } } }
}""" % PAGE

# Files that say who owns what. Lore must find that out alone.
ANSWER_FILE = re.compile(
    r"(^|/)(CODEOWNERS|OWNERS|OWNERS_ALIASES|MAINTAINERS|AUTHORS|component_owners)(\.\w+)?$", re.I)
ANSWER_TEXT = re.compile(r"code[\s_-]?owner|maintainer", re.I)
HIDDEN = "[hidden: this line is about who owns the code]"


# --- Download ---


def ask_github(after, owner, name):
    """One read-only request. Wait and try again when GitHub is busy."""
    command = ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"]
    if after:
        command += ["-f", f"after={after}"]
    for turn in range(TRIES):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode == 0:
            return json.loads(result.stdout)["data"]
        time.sleep(5 * 2 ** turn)
    sys.exit(f"GitHub did not answer. Run the same command again to continue.\n{result.stderr.strip()}")


def wait_for_limit(limit):
    if limit["remaining"] < 100:
        until = time.mktime(time.strptime(limit["resetAt"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
        print("The GitHub limit is almost used up. Waiting.", flush=True)
        time.sleep(max(0, until - time.time()) + 5)


def pull_requests_in(page):
    """The merged pull requests of one page, newest first, as (pull request, its commit)."""
    for commit in page["nodes"]:
        for pr in commit["associatedPullRequests"]["nodes"]:
            if pr["mergedAt"] and (pr["mergeCommit"] or {}).get("oid") == commit["oid"]:
                yield {**pr, "commit": commit["oid"]}


def download(owner, name, count, folder, ask=ask_github):
    """Return (pull requests, commits seen). Each page is saved, so a second run continues."""
    folder.mkdir(parents=True, exist_ok=True)
    found, seen, after = [], 0, None
    for number in range(1, 10_000):
        file = folder / f"page-{number:04}.json"
        if file.exists():
            page = json.loads(file.read_text(encoding="utf-8"))
        else:
            data = ask(after, owner, name)
            page = data["repository"]["defaultBranchRef"]["target"]["history"]
            draft = file.with_suffix(".part")  # an interruption must not leave half a page
            draft.write_text(json.dumps(page), encoding="utf-8")
            draft.replace(file)
            print(f"  page {number}: {len(found)} pull requests so far", flush=True)
            wait_for_limit(data["rateLimit"])
        seen += len(page["nodes"])
        found += [pr for pr in pull_requests_in(page) if is_person(pr["author"])]
        after = page["pageInfo"]["endCursor"]
        if len(found) >= count or not page["pageInfo"]["hasNextPage"]:
            break
    return found[:count], seen


def saved_commits(downloads):
    """Every downloaded commit once, newest first: the last update, the ones before it, and the first download."""
    folders = [*sorted((downloads / "updates").glob("[0-9]*"), reverse=True), downloads / "pages"]
    found = {}
    for file in (file for folder in folders for file in sorted(folder.glob("page-*.json"))):
        for commit in json.loads(file.read_text(encoding="utf-8"))["nodes"]:
            found.setdefault(commit["oid"], commit)
    return list(found.values())


def download_new(owner, name, downloads, ask=ask_github):
    """Download the commits that are newer than the saved ones. Return how many there are."""
    known = {commit["oid"] for commit in saved_commits(downloads)}
    updates = downloads / "updates"
    draft = updates / "next"  # counts only when it is complete, so an interruption leaves no hole
    shutil.rmtree(draft, ignore_errors=True)
    draft.mkdir(parents=True)
    new, after = 0, None
    for number in range(1, MOST_NEW + 1):
        data = ask(after, owner, name)
        page = data["repository"]["defaultBranchRef"]["target"]["history"]
        fresh = [commit for commit in page["nodes"] if commit["oid"] not in known]
        new += len(fresh)
        write_json(draft / f"page-{number:04}.json", {**page, "nodes": fresh})
        if len(fresh) < len(page["nodes"]) or not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
        wait_for_limit(data["rateLimit"])
    else:
        sys.exit("Too much is new. Import the project again into another folder.")
    if new:
        draft.rename(updates / f"{len(list(updates.glob('[0-9]*'))) + 1:04}")
    return new


def git(repo, *args, text=None, env=None):
    result = subprocess.run(["git", *args], cwd=repo, input=text, capture_output=True, check=True,
                            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, **(env or {})})
    return result.stdout.decode("utf-8", "surrogateescape")


def fetch_history(owner, name, newest, oldest, depth, folder):
    """Get only the needed commits. Nothing is checked out, so no code of the project can run."""
    if not folder.exists():
        folder.mkdir(parents=True)
        git(folder, "init", "--quiet", "--bare")
    try:
        for commit in (f"{oldest}^", newest):
            git(folder, "cat-file", "-e", commit)
    except subprocess.CalledProcessError:
        print(f"  Git history, {depth} commits", flush=True)
        git(folder, "-c", "credential.helper=!gh auth git-credential", "fetch", "--quiet", "--no-tags",
            f"--depth={depth}", f"https://github.com/{owner}/{name}.git", f"+{newest}:refs/heads/newest")


# --- What Lore may read ---


def is_person(author):
    """Not a bot, and not a deleted account."""
    return bool(author) and author["__typename"] == "User" and not re.search(
        r"(^bot[-_]|[-_]bot$|\[bot\]$)", author["login"], re.I)


def clean(text, limit):
    """Remove template notes and lines that give away the owners. Return shorter text."""
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S).replace("\r", "")
    lines = [HIDDEN if ANSWER_TEXT.search(line) else line for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return text if len(text) <= limit else text[:limit] + " [...]"


def split_folders(files_by_pr, share=AREA_SHARE, services=()):
    """Choose the areas from the folders and the number of pull requests, never from the owners.

    services: folders that the project itself calls a service. Each is one area, however quiet or busy it is.
    """
    enough = max(3, round(len(files_by_pr) * share))
    changed = defaultdict(set)
    for number, files in files_by_pr.items():
        for file in files:
            parts = file.split("/")[:-1]
            for depth in range(1, min(len(parts), DEEPEST) + 1):
                changed["/".join(parts[:depth])].add(number)
    return {folder for folder, numbers in changed.items() if ("/" not in folder or len(numbers) >= enough)
            and not any(folder.startswith(f"{service}/") for service in services)} | set(services)


def area_of(file, folders):
    """The deepest area that holds the file. An empty text means the files at the top."""
    parts = file.split("/")[:-1]
    for depth in range(len(parts), 0, -1):
        if "/".join(parts[:depth]) in folders:
            return "/".join(parts[:depth])
    return ""


def service_name(folder):
    return folder.strip(".").replace("/", "-") or TOP


def name_areas(folders, known):
    """{folder: name}. known: the names that the project or an earlier import gave."""
    names = {folder: known.get(folder) or service_name(folder) for folder in {*folders, ""}}
    taken = list(names.values())
    names = {folder: name if taken.count(name) == 1 else service_name(folder) for folder, name in names.items()}
    if len(set(names.values())) < len(names):
        sys.exit("Two folders would get the same service name. This project needs another naming rule.")
    return names


def files_at(repo, commit):
    """{file: (mode, id)}, without the files that give the answer."""
    found = {}
    for row in git(repo, "ls-tree", "-r", "-z", commit).split("\0"):
        if row:
            about, file = row.split("\t", 1)
            mode, kind, id_ = about.split()
            if kind == "blob" and not ANSWER_FILE.search(file):
                found[file] = mode, id_
    return found


def by_area(files, folders):
    """{area: {file inside the area: (mode, id)}}"""
    found = defaultdict(dict)
    for file, entry in files.items():
        area = area_of(file, folders)
        found[area][file.removeprefix(area).lstrip("/")] = entry
    return found


def email_of(login):
    return f"{login}@users.noreply.github.com"


def save_commit(repo, files, parent, title, login, day):
    """Write one commit that holds only the files of one area. Return its id."""
    index = repo.resolve() / "area.index"
    index.unlink(missing_ok=True)
    env = {"GIT_INDEX_FILE": str(index)}
    rows = "".join(f"{mode} {id_}\t{file}\0" for file, (mode, id_) in files.items())
    git(repo, "update-index", "-z", "--index-info", text=rows.encode("utf-8", "surrogateescape"), env=env)
    tree = git(repo, "write-tree", env=env).strip()
    index.unlink(missing_ok=True)
    who = {f"GIT_{part}_{key}": value for part in ("AUTHOR", "COMMITTER") for key, value in
           (("NAME", login), ("EMAIL", email_of(login)), ("DATE", day))}
    return git(repo, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", title, env=who).strip()


def before(repo, commit):
    """The commit before this one. The first commit of a project has none."""
    first = "\nparent " not in git(repo, "cat-file", "-p", commit).split("\n\n")[0]
    return NOTHING if first else f"{commit}^"


def split_history(repo, pull_requests, folders):
    """Give every area its own history. Return ({area: last commit}, {number: changed areas}).

    A pull request that changes three areas becomes one commit in each of them.
    """
    last, now, areas = {}, {}, {}

    def move_to(commit, title, login, day):
        """Save what changed in each area since its last commit."""
        after = by_area(files_at(repo, commit), folders)
        changed = {area for area in {*now, *after} if now.get(area, {}) != after.get(area, {})}
        for area in sorted(changed):
            last[area] = save_commit(repo, after.get(area, {}), last.get(area), title, login, day)
            now[area] = after.get(area, {})
        return changed

    for pr in pull_requests:  # oldest first
        move_to(before(repo, pr["commit"]), OUTSIDE, "nobody", pr["mergedAt"])
        areas[pr["number"]] = move_to(pr["commit"], commit_title(pr), pr["author"]["login"], pr["mergedAt"])
    return last, areas


def commit_title(pr):
    """Lore links a commit to its pull request by the number at the end of the title."""
    title = " ".join(clean(pr["title"], 200).split())
    return re.sub(rf"\s*\(#{pr['number']}\)$", "", title) + f" (#{pr['number']})"


def reviews_in(pr, area, folders):
    """Return (who approved, comments). A comment on a file belongs only to the area of that file."""
    approved, comments = [], []
    for review in pr["reviews"]["nodes"]:
        author = review["author"]
        if not is_person(author) or author["login"] == pr["author"]["login"]:
            continue
        if review["state"] == "APPROVED" and author["login"] not in approved:
            approved.append(author["login"])
        texts = [review["body"], *(comment["body"] for comment in review["comments"]["nodes"]
                                   if area_of(comment["path"], folders) == area
                                   and not ANSWER_FILE.search(comment["path"]))]
        comments += [{"by": author["login"], "comment": text}
                     for text in (clean(text, MAX_COMMENT) for text in texts) if text]
    return approved, comments


def ticket_of(pr):
    issue = next(iter(pr["closingIssuesReferences"]["nodes"]), None)
    return issue and {
        "id": f"issue-{issue['number']}", "team": None, "created": issue["createdAt"][:10],
        "requested_by": (issue["author"] or {}).get("login"),
        "title": clean(issue["title"], 200), "description": clean(issue["body"], MAX_TEXT)}


def pull_request_records(pull_requests, areas, names):
    """One record for every area that a pull request changed."""
    records = []
    for pr in pull_requests:
        ticket = ticket_of(pr)
        for area in sorted(areas[pr["number"]]):
            approved, comments = reviews_in(pr, area, names)
            records.append({
                "service": names[area], "number": pr["number"], "date": pr["mergedAt"][:10],
                "author": pr["author"]["login"], "title": clean(pr["title"], 200),
                "description": clean(pr["body"], MAX_TEXT), "ticket": ticket and ticket["id"],
                "approved_by": approved, "reviews": comments})
    return records


def people_records(records):
    """GitHub has no list of employees, so this one holds whoever took part in the imported period.

    - active: they took part. Being quiet does not mean that someone left, and Lore is never told so
    - team: a team of one, because teams are not public. So Lore names a person where it names a team
    """
    last = {}
    for pr in records:
        for who in (pr["author"], *pr["approved_by"], *(review["by"] for review in pr["reviews"])):
            last[who] = max(last.get(who, ""), pr["date"])
    return [{"id": who, "name": who, "email": email_of(who), "active": True, "team": who, "manager": None,
             "role": f"contributor, last seen in the imported period on {day}"}
            for who, day in sorted(last.items(), key=lambda pair: pair[0].lower())]


def write_json(file, data):
    file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_sources(lore, pull_requests, areas, names):
    records = pull_request_records(pull_requests, areas, names)
    people = people_records(records)
    known = {person["id"] for person in people}
    tickets = {ticket["id"]: ticket for ticket in map(ticket_of, pull_requests) if ticket}
    for ticket in tickets.values():
        if ticket["requested_by"] not in known:
            ticket["requested_by"] = None
    changed = sorted({area for found in areas.values() for area in found})
    write_json(lore / "pull_requests.json", records)
    write_json(lore / "tickets.json", list(tickets.values()))
    write_json(lore / "hr.json", people)
    write_json(lore / "services.json", [
        {"id": names[area], "does": f"The files in {area}/" if area else "The files at the top",
         "registered_owner": None} for area in changed])
    write_json(lore / "slack.json", [])
    write_json(lore / "documents.json", [])
    write_json(lore / "access.json", {})
    return changed, records, people


def copy_repos(repo, lore, last, changed, names):
    """Copy only the filtered history, so that nothing hidden is left in what Lore reads."""
    shutil.rmtree(lore / "repos", ignore_errors=True)
    for area in changed:
        target = lore / "repos" / names[area]
        target.mkdir(parents=True)
        git(target, "init", "--quiet", "--initial-branch=main")
        git(repo, "update-ref", "refs/copy/now", last[area])
        git(target, "fetch", "--quiet", "--no-tags", "--update-head-ok", str(repo.resolve()),
            "+refs/copy/now:refs/heads/main")


def build(repo, pull_requests, into, areas_before=None):
    """Write everything that Lore reads. Pull requests are oldest first.

    areas_before: {name: folder} of an earlier import. They stay, so that an update does not move or rename code.
    """
    files = {pr["number"]: [file for file in git(
        repo, "diff-tree", "-r", "-z", "--no-renames", "--name-only", before(repo, pr["commit"]), pr["commit"],
    ).split("\0") if file and not ANSWER_FILE.search(file)] for pr in pull_requests}
    newest = pull_requests[-1]["commit"]
    if areas_before is None:
        known = declared_services(files_at(repo, newest), lambda file: git(repo, "show", f"{newest}:{file}"))
        folders = split_folders(files, services=known)
    else:
        known = {folder: name for name, folder in areas_before.items()}
        folders = {*known, *(folder for folder in split_folders(files) if "/" not in folder)}
    names = name_areas(folders, known)

    lore = into / "lore"
    lore.mkdir(parents=True, exist_ok=True)
    last, areas = split_history(repo, pull_requests, folders)
    changed, records, people = write_sources(lore, pull_requests, areas, names)
    copy_repos(repo, lore, last, changed, names)
    write_json(into / "areas.json", {names[area]: area for area in changed})
    return changed, records, people


def main():
    parser = argparse.ArgumentParser(description="Import a GitHub project for Lore. Only reads from GitHub.")
    parser.add_argument("project", help="owner/name")
    parser.add_argument("--prs", type=int, default=500, help="how many merged pull requests, newest first")
    parser.add_argument("--into", type=Path, default=Path("build-github"), help="the output folder")
    parser.add_argument("--update", action="store_true", help="add only the pull requests that are new")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.project):
        sys.exit("Write the project as owner/name.")
    owner, name = args.project.split("/")

    downloads, note = args.into / "download", args.into / "download" / "project.txt"
    if note.exists() and note.read_text(encoding="utf-8") != args.project:
        sys.exit(f"{args.into} holds another project. Choose a different folder with --into.")
    downloads.mkdir(parents=True, exist_ok=True)
    note.write_text(args.project, encoding="utf-8")

    print(f"Reading {args.project}")
    areas_file, areas_before = args.into / "areas.json", None
    if args.update:
        if not areas_file.exists():
            sys.exit("This project was not imported yet. Run it once without --update.")
        areas_before = json.loads(areas_file.read_text(encoding="utf-8"))
        print(f"{download_new(owner, name, downloads)} new commits", flush=True)
    else:
        download(owner, name, args.prs, downloads / "pages")
    commits = saved_commits(downloads)
    pull_requests = {pr["number"]: pr for pr in pull_requests_in({"nodes": commits}) if is_person(pr["author"])}
    if not pull_requests:
        sys.exit("No merged pull requests were found.")
    count_file = downloads / "count.txt"  # the first download can hold a few more than were asked for
    if not args.update:
        count_file.write_text(str(args.prs), encoding="utf-8")
    first = {commit["oid"] for file in (downloads / "pages").glob("page-*.json")
             for commit in json.loads(file.read_text(encoding="utf-8"))["nodes"]}
    count = int(count_file.read_text(encoding="utf-8")) if count_file.exists() else args.prs
    since = [pr for pr in pull_requests.values() if pr["commit"] not in first]
    pull_requests = since + [pr for pr in pull_requests.values() if pr["commit"] in first][:count]
    repo = downloads / "history.git"
    fetch_history(owner, name, commits[0]["oid"], pull_requests[-1]["commit"], len(commits) + 1, repo)

    pull_requests.reverse()
    changed, records, people = build(repo, pull_requests, args.into, areas_before)
    (args.into / "newest.txt").write_text(commits[0]["oid"], encoding="utf-8")
    print(f"{len(pull_requests)} pull requests, {pull_requests[0]['mergedAt'][:10]} to "
          f"{pull_requests[-1]['mergedAt'][:10]}, in {len(changed)} areas ({len(records)} records), "
          f"{len(people)} people")
    print(f"Next: LORE_SOURCE={args.into / 'lore'} uv run lore owners")


if __name__ == "__main__":
    main()
