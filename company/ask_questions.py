"""Ask the chat everyday questions, with the real local model, and check the answers.

    uv run python company/ask_questions.py            # the questions used to improve the chat
    uv run python company/ask_questions.py --final    # questions that were kept apart
    uv run python company/ask_questions.py --links    # which service needs which
    (add --no-model to see what rules understand alone)

The questions and the words that a right answer needs are in questions_people_ask.yaml.
"""

import json
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import chat
import saved
import yaml
from demo import build_company

from lore import model
from lore.pipeline import prepare

QUESTIONS = Path(__file__).with_name("questions_people_ask.yaml")
DOES_NOT_KNOW = ("I cannot help with that", "I found nothing about that", "I am not sure what you mean")


def is_right(answer, expect):
    if expect == "nothing":
        return answer.get("title") in DOES_NOT_KNOW
    text = json.dumps({part: value for part, value in answer.items() if part not in ("steps", "about")}, ensure_ascii=False)
    return answer.get("title") not in DOES_NOT_KNOW and all(any(word in text for word in group) for group in expect)


def main():
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))[
        next((group for group in ("final", "links") if f"--{group}" in sys.argv), "development")]
    route = chat.route_by_names if "--no-model" in sys.argv else chat.route
    with tempfile.TemporaryDirectory() as folder:
        source = build_company(folder)
        model.answer_from = saved.known_first()
        with closing(prepare(source)[0]) as db:
            right = 0
            for question in questions:
                answer = chat.reply(db, source, question["ask"], None, route)
                right += (good := is_right(answer, question["expect"]))
                shown = {part: value for part, value in answer.items() if part not in ("steps", "about", "proof") and value}
                print(f"{'right' if good else 'WRONG'}  {question['ask']}\n       {json.dumps(shown, ensure_ascii=False)[:400]}")
    print(f"{right} of {len(questions)} right")


if __name__ == "__main__":
    main()
