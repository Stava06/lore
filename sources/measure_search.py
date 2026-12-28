"""Can Lore find a change when the question uses other words?

    uv run python sources/measure_search.py ggml-org/llama.cpp --into build-github-history
    uv run python sources/measure_search.py ggml-org/llama.cpp --into build-github-history --final

A question is the title of a real issue, written by someone who did not write the fix. The answer is
the pull request that closed the issue. Lore does not get the link between them.
The rules are in docs/search.md. They were written before the search was built.

It only reads from GitHub, through `gh`. Only counts are printed.
"""

import argparse
import json
import math
import re
import urllib.request
from collections import Counter
from pathlib import Path

import github
from measure_owners import sign_test

from lore.answers import key_words
from lore.search import Texts, words_of

KIND = re.compile(r"^\s*((misc\.?|eval|compile|research)?\s*(bug|feature request|research|enhancement)\s*:|\[[^]]*\])\s*", re.I)
FIRST = (1, 5)
SMALL_MODEL = "nomic-embed-text"  # only for this comparison. Lore does not use it
QUESTION, TEXT = "search_query: ", "search_document: "  # it wants to know which one it reads


def read(project, count, into):
    """({number: text of the pull request}, [(issue, question, {right numbers})])"""
    pull_requests, _ = github.download(*project.split("/"), count, into / "pages")
    texts = {pr["number"]: f"{pr['title']}\n{pr['body'] or ''}" for pr in pull_requests}
    issues = {}
    for pr in pull_requests:
        for issue in pr["closingIssuesReferences"]["nodes"]:
            if (issue["author"] or {}).get("login") != pr["author"]["login"]:
                issues.setdefault(issue["number"], (KIND.sub("", issue["title"]), set()))[1].add(pr["number"])
    return texts, [(number, *issue) for number, issue in sorted(issues.items())]


def before(question, texts):
    """The search that Lore had: the most words, and then the newest."""
    words = key_words(question)
    found = {key: sum(word in text.lower() for word in words) for key, text in texts.items()}
    return sorted((key for key, score in found.items() if score), key=lambda key: (-found[key], -key))


def meanings(texts, kind=TEXT):
    """A list of numbers for each text. Texts with a similar meaning get similar numbers."""
    found = []
    for start in range(0, len(texts), 32):
        body = {"model": SMALL_MODEL, "input": [kind + text[:2000] for text in texts[start:start + 32]]}
        request = urllib.request.Request("http://localhost:11434/api/embed", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            found += json.load(response)["embeddings"]
    return found


def together(*lists):
    """Join ordered lists. High places in both win."""
    points = Counter()
    for keys in lists:
        for place, key in enumerate(keys):
            points[key] += 1 / (60 + place)
    return [key for key, _ in points.most_common()]


def known_meanings(texts, into):
    """Kept in a file, because thousands of texts need a few minutes."""
    saved = into / "meanings.json"
    known = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    if missing := [key for key in texts if str(key) not in known]:
        known.update(zip(map(str, missing), meanings([texts[key] for key in missing])))
        saved.write_text(json.dumps(known), encoding="utf-8")
    return {key: known[str(key)] for key in texts}


def few_shared_words(question, right, texts):
    words = set(words_of(question))
    return all(len(words & set(words_of(texts[key]))) < len(words) / 2 for key in right)


def summary(rows):
    result = {}
    for method in rows[0][0] if rows else ():
        hits = {first: [bool(right & set(found[method][:first])) for found, right in rows] for first in FIRST}
        base = [bool(right & set(found["Lore before"][:5])) for found, right in rows]
        better = sum(a and not b for a, b in zip(hits[5], base))
        worse = sum(b and not a for a, b in zip(hits[5], base))
        result[method] = {"first": sum(hits[1]), "in the first 5": sum(hits[5]), "better than before": better,
                          "worse than before": worse, "chance": float(f"{sign_test(better, worse):.2g}")}
    return {"questions": len(rows), "methods": result}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--prs", type=int, default=2500)
    parser.add_argument("--into", type=Path, required=True)
    parser.add_argument("--final", action="store_true")
    options = parser.parse_args()

    texts, issues = read(options.project, options.prs, options.into)
    known = known_meanings(texts, options.into)
    issues = [issue for issue in issues if issue[0] % 2 == options.final]
    asked = meanings([question for _, question, _ in issues], QUESTION)
    texts_now, rows, other_words = Texts({key: (text, "") for key, text in texts.items()}), [], []
    for (_, question, right), meaning in zip(issues, asked):
        words = [close.key for _, close in texts_now.search(question)]
        near = sorted(known, key=lambda key: -math.sumprod(meaning, known[key]))
        found = {"Lore before": before(question, texts), "Lore now": words, "meaning": near,
                 "Lore now and meaning": together(words, near)}
        rows.append((found, right))
        if few_shared_words(question, right, texts):
            other_words.append(rows[-1])
    print(json.dumps({"part": "final" if options.final else "development", "all": summary(rows),
                      "few shared words": summary(other_words)}, indent=2))


if __name__ == "__main__":
    main()
