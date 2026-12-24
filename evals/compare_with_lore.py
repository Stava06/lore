"""Ask the same assistant the same questions, with the raw files and with Lore.

    uv run python evals/compare_with_lore.py [--large] [QUESTION_ID ...]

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
}
MODEL, EFFORT = "claude-opus-5-6", "medium"
AT_ONCE = 4

PROMPT = """You help people in a software company. Today is 2026-12-01.
{name} ({role}) asks:

{question}

Use your tools to find the answer. The company's information is {where}.
Reply in at most 120 words. Say what you are not sure about."""

SETUPS = {
    "raw": {
        "where": "in the folder build/: Git repositories in build/repos, and JSON files "
                 "with pull requests, tickets, documents, Slack messages, access, "
                 "services and HR data",
        "flags": ["--tools", "Read,Grep,Glob,Bash",
                  "--allowedTools", "Read", "Grep", "Glob", "Bash(git *)", "Bash(ls *)",
                  "Bash(cat *)", "Bash(grep *)"],
    },
    "lore": {
        "where": "available through the lore tools",
        "flags": ["--tools", "", "--allowedTools", "mcp__lore",
                  "--mcp-config", json.dumps({"mcpServers": {"lore": {
                      "command": str(ROOT / ".venv/bin/lore"), "args": ["serve"]}}})],
    },
}


def ask(job):
    question, person, setup, clean, results = job
    with tempfile.TemporaryDirectory(prefix="company-") as folder:
        shutil.copytree(clean, Path(folder) / "build")
        if setup == "raw":
            (Path(folder) / "build/lore.db").unlink()
        prompt = PROMPT.format(name=person["name"], role=person["role"],
                               question=question["question"], where=SETUPS[setup]["where"])
        started = time.monotonic()
        run = subprocess.run(
            ["claude", "-p", "--restricted", "--strict-mcp-config", "--no-session-persistence",
             "--model", MODEL, "--effort", EFFORT, "--output-format", "stream-json",
             "--verbose", *SETUPS[setup]["flags"]],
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
        return question["id"], setup, f"FAILED: {final.get('result') or run.stderr[-300:]}"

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
    path = results / f"{question['id']}-{setup}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return question["id"], setup, f"{seconds}s, {len(calls)} tool calls"


def main():
    wanted = [word for word in sys.argv[1:] if word != "--large"]
    source, questions, results = COMPANIES["large" if "--large" in sys.argv else "small"]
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
        jobs = [(q, people[q["asked_by"]], setup, clean, results)
                for q in questions if not wanted or q["id"] in wanted for setup in SETUPS
                if not (results / f"{q['id']}-{setup}.json").exists()]
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for result in pool.map(ask, jobs):
                print(*result, flush=True)


if __name__ == "__main__":
    main()
