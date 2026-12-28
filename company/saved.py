"""Run the small company without the local model, with answers that it gave earlier.

    uv run python company/saved.py    # ask the model again, and save its answers

Every answer in saved_answers.json came from the real model, and belongs to one exact question.
A question that was never asked has no answer, so nothing is invented. Rules, decisions and
quote checks still run as usual. Only the model's own words are saved.
"""

import hashlib
import json
import os
import re
import tempfile
import urllib.request
from contextlib import closing
from pathlib import Path
from urllib.error import URLError

from lore import model
from lore.understand import MODEL

FILE = Path(__file__).with_name("saved_answers.json")
INSTALLED = "http://localhost:11434/api/tags"


def model_is_ready():
    try:
        with urllib.request.urlopen(INSTALLED, timeout=3) as response:
            return any(m["name"] == MODEL for m in json.load(response)["models"])
    except OSError:
        return False


def key_of(*question):
    return hashlib.sha256(json.dumps(question).encode()).hexdigest()


def plain_git():
    """Personal Git settings can change how a diff looks, and then the question is not the same."""
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def known_answers():
    """What this model already answered about the invented company. The same question needs no second answer."""
    plain_git()
    return json.loads(FILE.read_text(encoding="utf-8"))


def use_saved_answers():
    answers = json.loads(FILE.read_text(encoding="utf-8"))

    def find(*question):
        if (key := key_of(*question)) not in answers:
            raise URLError("the model never answered this question")
        return answers[key]
    plain_git()
    model.answer_from = find


def known_first():
    """Answer from what is saved, and ask the model only what is new."""
    answers = known_answers()
    return lambda *question: answers.get(key_of(*question)) or model.ask_ollama(*question)


def suggested_questions():
    """The questions that the page offers."""
    import chat
    page = chat.PAGE.read_text(encoding="utf-8")
    first, why = (json.loads(re.search(rf"const {name} = (.+);", page)[1]) for name in ("FIRST", "WHY"))
    return [*first, why]


def visit_everything():
    """Go through all that can happen with the page's buttons, and yield (what happened, database, source)."""
    import chat
    from lore.pipeline import prepare
    events = {"quiet hours": chat.merge_quiet_hours, "billing": chat.merge_billing, "slack": chat.write_in_slack}
    for order in (["quiet hours", "slack", "billing"], ["billing", "quiet hours", "slack"], ["quiet hours", "billing"]):
        with tempfile.TemporaryDirectory() as folder:
            source = chat.build_company(folder)
            for done in range(len(order) + 1):
                if done:
                    events[order[done - 1]](source)
                people = [None]
                for gone in people:  # the first round finds out who is on the map
                    chat.set_who_works_here(source, gone)
                    db, ready = prepare(source)
                    with closing(db):
                        if gone is None:
                            people += [p["id"] for p in chat.company_map(db, source, None, 0, None)["people"]]
                        yield [*order[:done], gone and f"{gone} left"], db if ready else None, source


def main():
    import chat
    if not model_is_ready():
        raise SystemExit(f"Start Ollama and check that {MODEL} is installed.")
    used = {}

    def remember(*question):
        key = key_of(*question)
        if key not in used:
            used[key] = model.ask_ollama(*question)
        return used[key]
    plain_git()
    model.answer_from = remember
    for happened, db, source in visit_everything():
        for question in suggested_questions():
            chat.reply(db, source, question)
        print(f"{len(used)} answers after: {', '.join(filter(None, happened)) or 'nothing'}", flush=True)
    FILE.write_text(json.dumps(used, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
