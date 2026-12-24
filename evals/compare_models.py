"""Compare local models on involvement cases with known answers.

Run: uv run python evals/compare_models.py MODEL [--think]
"""

import sys
import time
from pathlib import Path

import yaml

from lore.classify import classify_all
from lore.collect import collect
from lore.database import create
from lore.detect import detect_topics
from lore.understand import unclear_cases, understand

ROOT = Path(__file__).parent.parent


def company_cases():
    """The cases that the rules leave unclear, with the same input Lore will use."""
    source = ROOT / "build"
    db = create(":memory:")
    collect(db, source)
    detect_topics(db, source)
    classify_all(db, source)

    answers = correct_answers()
    for _, key, case in unclear_cases(db, source):
        yield key[2], case, answers[key]


def correct_answers():
    answers = {}
    for path in (ROOT / "company" / "stories").glob("*.yaml"):
        story = yaml.safe_load(path.read_text(encoding="utf-8"))
        for pr in story["pull_requests"]:
            key = (pr.get("service", story.get("service")), pr["number"])
            answers[*key, "author"] = pr["truth"]["author_did"]
            answers[*key, "reviewer"] = pr["truth"]["reviewer_did"]
    return answers


def extra_cases():
    for item in yaml.safe_load((ROOT / "evals" / "involvement.yaml").read_text(encoding="utf-8")):
        case = {k: v for k, v in item.items() if k not in ("part", "correct")}
        yield item["part"], case, item["correct"]


def run(model, think, name, cases):
    correct = 0
    for part, case, answer in cases:
        kind, reason = understand(model, part, case, think)
        correct += kind == answer
        if kind != answer:
            print(f"  wrong: {case['title']} [{part}] expected {answer}, got {kind}: {reason}")
    print(f"{name}: {correct} of {len(cases)} correct")


if __name__ == "__main__":
    model, think, started = sys.argv[1], "--think" in sys.argv, time.time()
    print(model, "(thinking)" if think else "")
    run(model, think, "company", list(company_cases()))
    run(model, think, "extra", list(extra_cases()))
    print(f"{time.time() - started:.0f} seconds")
