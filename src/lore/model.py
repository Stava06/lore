"""Talk to a model that runs on this computer, through Ollama."""

import json
import urllib.request

URL = "http://localhost:11434/api/chat"


def ask(model, system, data, schema, think=False):
    """Return the model's answer as a dict that follows the schema."""
    return answer_from(model, system, data, schema, think)


class NotYet(Exception):
    """This answer comes later. Until then Lore continues with what it knows, and says less."""


def ask_about_code(model, system, data, schema, think=False):
    """For the many questions about old code. Someone who shows Lore can let them wait (company/project.py)."""
    return (answer_about_code or answer_from)(model, system, data, schema, think)


def ask_ollama(model, system, data, schema, think):
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False, indent=2)},
        ],
        "format": schema,
        "stream": False,
        "think": think,
        "options": {"temperature": 0, "seed": 1, "num_ctx": 8192},
    }
    request = urllib.request.Request(
        URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(json.load(response)["message"]["content"])


answer_from = ask_ollama  # company/saved.py replaces it when there is no model
answer_about_code = None  # the same as answer_from
