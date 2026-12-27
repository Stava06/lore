"""Check whether the local model understands what free questions are about.

    uv run python evals/check_chat.py            # the questions used while building
    uv run python evals/check_chat.py --final    # new questions
"""

import sys
import tempfile
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "company"))

import chat  # noqa: E402
from demo import build_company, merge_quiet_hours  # noqa: E402

from lore.collect import collect  # noqa: E402
from lore.database import create  # noqa: E402
from lore.detect import detect_topics  # noqa: E402


def main():
    name = "chat_final" if "--final" in sys.argv else "chat"
    cases = yaml.safe_load((ROOT / f"evals/{name}.yaml").read_text(encoding="utf-8"))
    right, began = 0, time.time()
    with tempfile.TemporaryDirectory() as folder:
        source = build_company(folder)
        merge_quiet_hours(source)
        db = create(":memory:")
        collect(db, source)
        detect_topics(db, source)
        for question, kind, subject, *before in cases:
            found = chat.route(db, question, *before)
            ok = found["kind"] in kind.split("|") and (subject is None or subject in found.values())
            right += ok
            if not ok:
                print(f"wrong: {question}\n       expected {kind} {subject}, got {found}")
    print(f"{right} of {len(cases)} understood, {(time.time() - began) / len(cases):.1f} s each")


if __name__ == "__main__":
    main()
