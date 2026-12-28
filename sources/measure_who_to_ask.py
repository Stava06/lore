"""Go back in time in a real project: whom would Lore have named, and who really answered?

    uv run python sources/measure_who_to_ask.py ggml-org/llama.cpp --prs 2500 --into build-github-history
    uv run python sources/measure_who_to_ask.py ggml-org/llama.cpp --into build-github-history --final

For every pull request, Lore sees only what was merged before it. It gets the names of the changed
files and says who to ask. The answer key is who really reviewed the pull request.
The rules are in docs/who-to-ask.md. They were written before the final result.

It only reads from GitHub, through `gh`. Only counts are printed, never the names of people.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import github
from measure_owners import sign_test

from lore.classify import SHORT_COMMENT
from lore.suggest import APPROVED, COMMENTED, WROTE, Change, folder_of, is_clear, rank

ONLY_HISTORY, FINAL = 0.2, 0.6  # oldest first: only history, then the final part, then development
FIRST = (1, 3)


# --- Reading the project ---


def file_names(repo, commit):
    names = github.git(repo, "diff-tree", "-r", "-z", "--no-renames", "--name-only", f"{commit}^", commit)
    return frozenset(name for name in names.split("\0") if name and not github.ANSWER_FILE.search(name))


def reviewers(pr):
    """{person: COMMENTED or APPROVED}. A written comment counts more than an approval by the same person."""
    did = {}
    for review in pr["reviews"]["nodes"]:
        author = review["author"]
        if not github.is_person(author) or author["login"] == pr["author"]["login"]:
            continue
        texts = [review["body"], *(comment["body"] for comment in review["comments"]["nodes"])]
        if any(len((text or "").split()) > SHORT_COMMENT for text in texts):
            did[author["login"]] = COMMENTED
        else:
            did.setdefault(author["login"], APPROVED)
    return did


def to_change(pr, files):
    return Change(str(pr["number"]), date.fromisoformat(pr["mergedAt"][:10]).toordinal(), files,
                  {**reviewers(pr), pr["author"]["login"]: WROTE})


def read(project, count, into):
    """Return every pull request as a Change, oldest first. What was downloaded is not downloaded again."""
    owner, name = project.split("/")
    pull_requests, seen = github.download(owner, name, count, into / "pages")
    repo, first = into / "names.git", json.loads((into / "pages" / "page-0001.json").read_text(encoding="utf-8"))
    if not (repo / "ready").exists():
        repo.mkdir(parents=True, exist_ok=True)
        github.git(repo, "init", "--quiet", "--bare")
        github.git(repo, "-c", "credential.helper=!gh auth git-credential", "fetch", "--quiet", "--no-tags",
                   "--filter=blob:none", f"--depth={seen + 1}", f"https://github.com/{project}.git",
                   f"+{first['nodes'][0]['oid']}:refs/heads/newest")  # only names of files, no code
        (repo / "ready").write_text("yes", encoding="utf-8")
    saved = into / "files.json"  # Git needs a minute for all the names, so they are kept
    names = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    for pr in pull_requests:
        if pr["commit"] not in names:
            names[pr["commit"]] = sorted(file_names(repo, pr["commit"]))
    saved.write_text(json.dumps(names), encoding="utf-8")
    return [to_change(pr, frozenset(names[pr["commit"]])) for pr in reversed(pull_requests)]


# --- The simple methods ---


def most_often(changes, near, parts):
    """Whoever took part in most of the changes for which near(change) is true."""
    count = Counter(who for change in changes if near(change) for who, part in change.did.items() if part in parts)
    return [who for who, _ in sorted(count.items(), key=lambda pair: (-pair[1], pair[0]))]


def simple_methods(asked, before, service_of):
    """Each method tries the same files, then the same folder, the same area, and the whole project."""
    folders, services = {folder_of(file) for file in asked}, {service_of(file) for file in asked}
    steps = (lambda change: change.files & asked,
             lambda change: any(folder_of(file) in folders for file in change.files),
             lambda change: any(service_of(file) in services for file in change.files),
             lambda change: True)
    everyone = (WROTE, COMMENTED, APPROVED)

    def nearest_first(parts):
        names = [who for near in steps for who in most_often(before, near, parts)]
        return list(dict.fromkeys(names))
    return {
        "Lore before": most_often(before, steps[2], (WROTE, COMMENTED)),
        "Git history": nearest_first((WROTE,)),
        "last to change the files": list(dict.fromkeys(
            who for near in steps for change in reversed(before) if near(change)
            for who, part in change.did.items() if part == WROTE)),
        "took part most often in the area": list(dict.fromkeys(
            most_often(before, steps[2], everyone) + most_often(before, steps[3], everyone))),
        "took part most often in the files": nearest_first(everyone),
        "reviews most in the project": most_often(before, steps[3], (COMMENTED, APPROVED)),
    }


# --- The comparison ---


def cases(changes, start, end, service_of):
    """Yield (who really answered, {method: names, best first}, whether Lore's first name is far ahead)."""
    for place in range(start, end):
        change = changes[place]
        author = next(who for who, part in change.did.items() if part == WROTE)
        answered = {who: part for who, part in change.did.items() if who != author}
        if not answered or not change.files:
            continue
        before = changes[:place]
        ranked = [found for found in rank(change.files, before, service_of) if found[0] != author]
        named = {"Lore": [who for who, *_ in ranked],
                 **simple_methods(change.files, before, service_of)}
        yield answered, {method: [who for who in names if who != author] for method, names in named.items()}, is_clear(ranked)


def summary(found, only=(COMMENTED, APPROVED)):
    found = [({who for who, part in answered.items() if part in only}, named, clear) for answered, named, clear in found]
    found = [row for row in found if row[0]]
    hits = {method: {first: [bool(answered & set(named[method][:first])) for answered, named, _ in found]
                     for first in FIRST} for method in found[0][1]}
    result = {}
    for method, right in hits.items():
        pairs = list(zip(hits["Lore"][1], right[1]))
        wins, losses = sum(a and not b for a, b in pairs), sum(b and not a for a, b in pairs)
        result[method] = {**{f"in the first {first}": sum(right[first]) for first in FIRST},
                          "only Lore is right": wins, "only this one is right": losses,
                          "chance": float(f"{sign_test(wins, losses):.2g}") if wins + losses else 1.0}
    ahead = [right for right, (*_, clear) in zip(hits["Lore"][1], found) if clear]
    return {"pull requests": len(found), "methods": result,
            "when Lore's first name is far ahead": f"{sum(ahead)} of {len(ahead)}",
            "otherwise": f"{sum(hits['Lore'][1]) - sum(ahead)} of {len(found) - len(ahead)}"}


def areas(changes):
    """The same folders that an import makes into services."""
    folders = github.split_folders({change.name: change.files for change in changes})
    return lambda file: github.area_of(file, folders)


def main():
    parser = argparse.ArgumentParser(description="Compare whom Lore names with who really answered.")
    parser.add_argument("project", help="owner/name")
    parser.add_argument("--prs", type=int, default=2500, help="how many merged pull requests, newest first")
    parser.add_argument("--into", type=Path, default=Path("build-github-history"))
    parser.add_argument("--final", action="store_true", help="the part that was not used to choose the numbers")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.project):
        sys.exit("Write the project as owner/name.")

    changes = read(args.project, args.prs, args.into)
    first, last = round(len(changes) * ONLY_HISTORY), round(len(changes) * FINAL)
    start, end = (first, last) if args.final else (last, len(changes))
    found = list(cases(changes, start, end, areas(changes[:first])))
    print(json.dumps({"part": "final" if args.final else "development",
                      "anyone who reviewed": summary(found),
                      "whoever wrote a real comment": summary(found, (COMMENTED,))}, indent=2))


if __name__ == "__main__":
    main()
