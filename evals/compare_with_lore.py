"""Ask the same assistant the same questions, with the raw files and with Lore.

    uv run python evals/compare_with_lore.py [--large | --hard] [QUESTION_ID ...]

Each run is a new Claude Code conversation in its own temporary folder, which holds
only what Lore itself collects from. The answer key in company/ is never copied.
Uses your Claude quota. Answers that were already saved are not asked again.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from lore.ownership import decide_all
from lore.pipeline import prepare

ROOT = Path(__file__).parent.parent
COMPANIES = {  # name: (what Lore may read, questions, results)
    "small": (ROOT / "build", ROOT / "company/questions.yaml", ROOT / "evals/results"),
    "large": (ROOT / "build-large", ROOT / "company/large/questions.yaml",
              ROOT / "evals/results-large"),
    "hard": (ROOT / "build-large", ROOT / "company/large/hard_questions.yaml",
             ROOT / "evals/results-hard"),
}
# Which setups to compare, and how many times to ask each question.
PLANS = {"small": (["raw", "lore"], 1), "large": (["raw", "lore"], 1), "hard": (["raw", "both"], 2)}
MODEL, EFFORT = "claude-opus-5-6", "medium"
AT_ONCE = 4

PROMPT = """You help people in a software company. Today is 2026-12-01.
{name} ({role}) asks:

{question}

Use your tools to find the answer. The company's information is {where}.
Reply in at most 120 words. Say what you are not sure about."""

FILES = ("in the folder build/: Git repositories in build/repos, and JSON files "
         "with pull requests, tickets, documents, Slack messages, access, "
         "services and HR data")
FILE_TOOLS = ["Read", "Grep", "Glob", "Bash(git *)", "Bash(ls *)", "Bash(cat *)", "Bash(grep *)"]
SETUPS = {  # name: (where the information is, built-in tools, allowed tools)
    "raw": (FILES, "Read,Grep,Glob,Bash", FILE_TOOLS),
    "lore": ("available through the lore tools", "", ["mcp__lore"]),
    "both": (f"{FILES}. The lore tools answer questions from the same information",
             "Read,Grep,Glob,Bash", [*FILE_TOOLS, "mcp__lore"]),
}


def lore_server(folder):
    """Start Lore in its own folder, so its database is not one of the files."""
    command = 'cd "$1" && exec "$2" serve'
    return {"mcpServers": {"lore": {
        "command": "sh", "args": ["-c", command, "sh", folder, str(ROOT / ".venv/bin/lore")]}}}


def ask(job):
    question, person, setup, clean, path = job
    where, tools, allowed = SETUPS[setup]
    with tempfile.TemporaryDirectory(prefix="company-") as folder, \
         tempfile.TemporaryDirectory(prefix="server-") as server:
        flags = ["--tools", tools, "--allowedTools", *allowed]
        if setup != "lore":
            shutil.copytree(clean, Path(folder) / "build", ignore=shutil.ignore_patterns("lore.db"))
        if setup != "raw":
            shutil.copytree(clean, Path(server) / "build")
            flags += ["--mcp-config", json.dumps(lore_server(server))]
        prompt = PROMPT.format(name=person["name"], role=person["role"],
                               question=question["question"], where=where)
        started = time.monotonic()
        run = subprocess.run(
            ["claude", "-p", "--restricted", "--strict-mcp-config", "--no-session-persistence",
             "--model", MODEL, "--effort", EFFORT, "--output-format", "stream-json",
             "--verbose", *flags],
            input=prompt, cwd=folder, capture_output=True, text=True, timeout=240)
        seconds = round(time.monotonic() - started, 1)

    calls, final = [], {}
    for line in run.stdout.splitlines():
        event = json.loads(line)
        if event["type"] == "assistant":
            calls += [{"tool": part["name"], "input": part["input"]}
                      for part in event["message"]["content"] if part["type"] == "tool_use"]
        elif event["type"] == "result":
            final = event
    if final.get("is_error", True):
        return path.stem, f"FAILED: {final.get('result') or run.stderr[-300:]}"

    usage = final["usage"]
    result = {
        "id": question["id"], "setup": setup, "model": MODEL,
        "question": question["question"], "reply": final["result"],
        "seconds": seconds, "tool_calls": calls,
        "input_tokens": sum(usage.get(key) or 0 for key in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
        "output_tokens": usage["output_tokens"],
        "refused_tools": len(final.get("permission_denials", [])),
    }
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    # The assistant may open its own saved output, whose path holds the user's name.
    path.write_text(text.replace(str(Path.home()), "~"), encoding="utf-8")
    return path.stem, f"{seconds}s, {len(calls)} tool calls"


def main():
    wanted = [word for word in sys.argv[1:] if not word.startswith("--")]
    name = next((n for n in COMPANIES if f"--{n}" in sys.argv), "small")
    source, questions, results = COMPANIES[name]
    setups, runs = PLANS[name]
    questions = yaml.safe_load(questions.read_text(encoding="utf-8"))
    results.mkdir(exist_ok=True)

    db, model_ready = prepare(source)
    db.close()
    if not model_ready:
        sys.exit("The local model is not running.")

    with tempfile.TemporaryDirectory() as folder:
        clean = Path(folder) / "build"
        shutil.copytree(source, clean)
        # Earlier corrections must not help Lore.
        db, _ = prepare(clean)
        db.execute("DELETE FROM corrections")
        decide_all(db, clean)
        db.close()

        people = {p["id"]: p for p in json.loads((clean / "hr.json").read_text())}
        jobs = []
        for run in range(1, runs + 1):
            for q in questions:
                for setup in setups:
                    path = results / f"{q['id']}-{setup}{f'-{run}' if runs > 1 else ''}.json"
                    if not path.exists() and (not wanted or q["id"] in wanted):
                        jobs.append((q, people[q["asked_by"]], setup, clean, path))
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for result in pool.map(ask, jobs):
                print(*result, flush=True)


if __name__ == "__main__":
    main()
