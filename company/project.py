"""Give the invented company the code of a real project from GitHub.

The code is real, and so are the people who wrote it: they appear with their GitHub names and what they really did.
The invented people stay next to them, with their Slack, tickets, documents and access lists. They get no real work.

sources/github.py does the import, and only reads. Everything stays in build-github/, which is not in Git.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError

from saved import key_of

from lore.collect import read_json
from lore.gaps import JUDGE, MATCH, PICK
from lore.model import NotYet
from lore.pipeline import last_update, only_one_writer
from lore.understand import SYSTEM

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "build-github"
IMPORTER = ROOT / "sources" / "github.py"
NAME = re.compile(r"[A-Za-z0-9][\w.-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
SUGGESTED = "ggml-org/llama.cpp"
SIZES = (50, 100, 250)  # pull requests
LOOK_EVERY = 60  # seconds between two looks for new pull requests
PORTION = 8  # answers of the model between two updates of the map
REASONS = (PICK, JUDGE, MATCH)
WHO_DID_WHAT = SYSTEM.split("{")[0]
SIGNED = re.compile(r"^\s*(co-authored|signed-off|reviewed|reported|suggested|acked|tested)-by:.*$", re.I | re.M)


def folder_of(name, root=None):
    return (root or FOLDER) / name.replace("/", "__")


def imported(root=None):
    """Names of the projects that are ready."""
    root = root or FOLDER
    return sorted(folder.name.replace("__", "/", 1) for folder in (root.iterdir() if root.is_dir() else [])
                  if (folder / "areas.json").exists())


def last_choice(root=None):
    """The project whose code was shown last, so that the next start shows it again. None is the invented code."""
    file = (root or FOLDER) / "last_choice.txt"
    name = file.read_text(encoding="utf-8").strip() if file.exists() else None
    return name if name in imported(root) else None


def remember_choice(name, root=None):
    root = root or FOLDER
    root.mkdir(exist_ok=True)
    (root / "last_choice.txt").write_text(name or "", encoding="utf-8")


# --- What the folders are called ---


def short_names(folders, before):
    """{long name: short name}, because people write ggml-cuda and not ggml-src-ggml-cuda. A name never changes."""
    last = {area: folder.split("/")[-1].strip(".") for area, folder in folders.items()}
    names = dict(before)
    for area in sorted(folders.keys() - before.keys()):
        # A name that the project itself chose stays, because its other services use it.
        if area != folders[area].strip(".").replace("/", "-") and folders[area]:
            names[area] = area
            continue
        # "backend" alone says too little, but ggml-cuda is a name of its own.
        only = re.search(r"\w[-_]\w", last[area]) and list(last.values()).count(last[area]) == 1
        name = re.sub(r"[^a-z0-9]+", "-", (last[area] if only else area).lower()).strip("-")
        names[area] = name if name and name not in names.values() else re.sub(r"[^a-z0-9]+", "-", area.lower())
    return names


def service_names(code):
    """Read the short names, and add the new ones. They are saved, so an update never renames a service."""
    file = code / "names.json"
    names = short_names(read_json(code / "areas.json"), read_json(file) if file.exists() else {})
    file.write_text(json.dumps(names, indent=1), encoding="utf-8")
    return names


# --- The company with this code ---


def is_real(person):
    """A contributor of the project. GitHub names no teams, so each one counts alone, as a team of one."""
    return person["team"] == person["id"]


def add_contributors(company, contributors):
    """Return the HR list with the real contributors in it, and {login: id in the list}."""
    invented = [person for person in company if not is_real(person)]
    taken = {person["id"] for person in invented}
    ids = {person["id"]: person["id"] + "-github" * (person["id"] in taken) for person in contributors}
    before = {person["id"]: person for person in company}  # somebody may be marked as gone on the page
    return [*invented, *({**person, **{key: value for key, value in before.get(ids[person["id"]], {}).items()
                                       if key in ("active", "left_in_demo")},
                          "id": ids[person["id"]], "team": ids[person["id"]],
                          "role": person["role"][0].upper() + person["role"][1:].replace(" seen in the imported period", " active")} for person in contributors)], ids


def pull_requests_of(code, ids, names):
    """The imported pull requests. A linked issue becomes part of the description."""
    issues = {issue["id"]: issue for issue in read_json(code / "lore" / "tickets.json")}

    def clean(text):
        return SIGNED.sub("", text).strip()  # these lines hold email addresses
    found = []
    for pr in read_json(code / "lore" / "pull_requests.json"):
        issue = issues.get(pr["ticket"])
        about = [pr["description"], f"GitHub {issue['id']}: {issue['title']}\n{issue['description']}" if issue else ""]
        found.append({
            **pr, "service": names[pr["service"]], "ticket": None,
            "description": clean("\n\n".join(filter(None, about))),
            "author": ids[pr["author"]], "approved_by": [ids[who] for who in pr["approved_by"]],
            "reviews": [{"by": ids[review["by"]], "comment": clean(review["comment"])} for review in pr["reviews"]]})
    return found


def put_code(source, code):
    """Replace the company's code with the imported code, and add the people who wrote it. Nothing else is touched."""
    names = service_names(code)
    people, ids = add_contributors(read_json(source / "hr.json"), read_json(code / "lore" / "hr.json"))
    pull_requests = pull_requests_of(code, ids, names)
    services = [{**service, "id": names[service["id"]]} for service in read_json(code / "lore" / "services.json")]
    draft, repos, old = source / "repos.next", source / "repos", source / "repos.old"
    for folder in (draft, old):
        shutil.rmtree(folder, ignore_errors=True)
    for repo in (code / "lore" / "repos").iterdir():
        shutil.copytree(repo, draft / names[repo.name])
    with only_one_writer(source):  # Lore must not read half of it
        for name, data in (("pull_requests.json", pull_requests), ("services.json", services), ("hr.json", people)):
            (source / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        repos.rename(old)
        draft.rename(repos)
    shutil.rmtree(old, ignore_errors=True)


# --- The model's answers about this code ---


def while_needed(ask, needed, stopped=()):
    """Return ask(), but not for a reading that is not needed any more. Then another code can be shown at once.

    stopped: the threads that read something older. They may still run, and must not ask in the name of the new one.
    """
    def find(*question):
        if not needed() or threading.current_thread() in stopped:
            raise URLError("another code was chosen")
        return ask(*question)
    return find


class Reading:
    """The model reads the old code in the background, while Lore already answers from what it knows.

    A project has hundreds of unclear cases, and each takes about ten seconds. Without this, the map and
    a new Slack message would wait until all of them are read. Every answer is kept, so it is asked only once.
    """

    def __init__(self, file, source, ask, known=()):
        self.file, self.source, self.ask = file, source, ask
        self.known, self.fresh, self.waiting = dict(known), {}, {}
        self.urgent = 0  # questions from Slack and from people, which go first
        self.pace = 10  # seconds for one answer, until it is measured
        self.writing = threading.Lock()
        for line in file.read_text(encoding="utf-8").splitlines() if file.exists() else []:
            try:
                key, answer = json.loads(line)
            except ValueError:
                continue  # the program was stopped in the middle of a line
            self.known[key] = answer

    def answer(self, *question):
        key = key_of(*question)
        if key in self.known:
            return self.known[key]
        if key not in self.fresh:
            self.waiting[key] = question
        raise NotYet

    def ask_first(self, *question):
        """For Slack and for people. The very first reading does not wait even for these, so the map comes at once."""
        key = key_of(*question)
        if key not in self.known and key not in self.fresh:
            if not last_update(self.source / "lore.db"):
                return self.answer(*question)
            self.urgent += 1
            try:
                self.keep(key, self.ask(*question), self.known)
            finally:
                self.urgent -= 1
        return self.known[key] if key in self.known else self.fresh[key]

    def keep(self, key, answer, where):
        where[key] = answer
        self.waiting.pop(key, None)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.writing, open(self.file, "a", encoding="utf-8") as saved:
            saved.write(json.dumps([key, answer], ensure_ascii=False) + "\n")

    def next(self):
        """Slack first, then who did what, because the map shows it. The reasons for changes come last."""
        def rank(key):
            asks = self.waiting.get(key, ("", ""))[1]
            return 0 if asks in REASONS else 1 if asks.startswith(WHO_DID_WHAT) else 2
        return max(reversed(list(self.waiting)), key=rank)  # the last one asked is about the newest work

    def run(self, needed):
        while needed():
            if self.urgent or not self.waiting:
                time.sleep(0.5)
                continue
            key = self.next()
            question, began = self.waiting.get(key), time.monotonic()
            if question is None:
                continue  # it was just answered for somebody who asked
            try:
                answer = self.ask(*question)
            except (URLError, TimeoutError, ValueError):
                time.sleep(5)
                continue
            self.pace += (time.monotonic() - began - self.pace) / 10
            self.keep(key, answer, self.fresh)
            if needed() and (not self.waiting or len(self.fresh) >= PORTION):
                self.hand_over()

    def left(self):
        """How many answers are missing, and about how many minutes they take."""
        return len(self.waiting), max(1, round(len(self.waiting) * self.pace / 60))

    def hand_over(self):
        """Lore notices the new file, like any other change in its sources."""
        self.known.update(self.fresh)
        self.fresh = {}
        draft = self.source / "read_by_model.next"
        draft.write_text(json.dumps({"answers": len(self.known)}), encoding="utf-8")
        draft.replace(self.source / "read_by_model.json")


def not_yet(*question):
    """Instead of the model, when it is not on this computer."""
    raise NotYet


# --- Import, and look for what is new ---


class Projects:
    """The imported projects. Only one import or update runs at a time."""

    def __init__(self, root=None):
        self.root = root or FOLDER
        self.lock = threading.Lock()
        self.busy = self.line = self.problem = self.looked = None

    def state(self):
        return {"ready": imported(self.root), "busy": self.busy, "line": self.line, "problem": self.problem,
                "looked": self.looked, "suggested": SUGGESTED, "sizes": SIZES}

    def start(self, name, count):
        """Begin to import a project. Return what is wrong with the request, or None."""
        if not NAME.fullmatch(name):
            return "Write the project as owner/name, for example " + SUGGESTED
        if count not in SIZES:
            return "Choose one of the sizes."
        if not shutil.which("gh"):
            return "Install the GitHub program gh from cli.github.com, and run: gh auth login"
        with self.lock:
            if self.busy:
                return f"{self.busy} is still being read."
            self.busy, self.line, self.problem = name, "Asking GitHub", None
        threading.Thread(target=self.read, args=(name, "--prs", str(count)), daemon=True).start()
        return None

    def read(self, name, *options):
        """Run the importer. Return whether it worked."""
        try:
            with subprocess.Popen([sys.executable, "-u", str(IMPORTER), name, *options,
                                   "--into", str(folder_of(name, self.root))],
                                  cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as run:
                last = ""
                for line in run.stdout:
                    last = self.line = line.strip() or last
            if run.returncode:
                raise OSError(last)
            self.problem = None
            return True
        except (OSError, subprocess.SubprocessError) as problem:
            self.problem = f"{name} could not be read. {problem}"
            return False
        finally:
            self.busy = self.line = None

    def newest(self, name):
        """The newest commit on GitHub. This small question needs no sign-in for a public project."""
        found = subprocess.run(
            ["git", "-c", "credential.helper=!gh auth git-credential", "ls-remote", f"https://github.com/{name}.git", "HEAD"],
            capture_output=True, text=True, timeout=30, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if found.returncode or not found.stdout:
            raise OSError("GitHub did not answer")
        return found.stdout.split()[0]

    def look(self, name):
        """Download what is new. Return whether anything is."""
        code = folder_of(name, self.root)
        saved, records = code / "newest.txt", code / "lore" / "pull_requests.json"
        try:
            newest = self.newest(name)
        except (OSError, subprocess.SubprocessError):
            self.problem = "GitHub did not answer. This is the code from the last time that it did."
            return False
        if saved.exists() and saved.read_text(encoding="utf-8") == newest:
            self.problem, self.looked = None, time.strftime("%H:%M")
            return False
        with self.lock:
            if self.busy:
                return False
            self.busy, self.line = name, "Something is new"
        before = records.read_bytes()
        worked = self.read(name, "--update")
        if worked:
            self.looked = time.strftime("%H:%M")
        return worked and records.read_bytes() != before
