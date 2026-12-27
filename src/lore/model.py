"""Talk to a model that runs on this computer, through Ollama."""

import json
import urllib.request

URL = "http://localhost:11434/api/chat"


def ask(model, system, data, schema, think=False):
    """Return the model's answer as a dict that follows the schema."""
    return answer_from(model, system, data, schema, think)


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
