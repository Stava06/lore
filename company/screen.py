"""One screen that shows Lore at work.

    uv run python company/screen.py             # opens the browser
    uv run python company/screen.py --no-open

It builds a new copy of the small company in a temporary folder and runs the real `lore watch`
on it. The buttons only change the company, as a merge or a Slack message would. Nothing tells
Lore about it, and no answer on the screen is prepared in advance.
"""

import json
import sqlite3
import sys
import tempfile
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from demo import MESSAGE, build_company, merge_two, write_in_slack

from lore.answers import KNOWS, current_state, responsible_team
from lore.changes import recent
from lore.corrections import NotAllowed
from lore.gaps import shown_reason
from lore.ownership import active_teams
from lore.pipeline import (after_a_correction, last_update, only_one_writer, sources_version,
                           update, watch)
from lore.setup import answer, open_questions, start
from lore.understand import MODEL

PORT = 8717
PAGE = Path(__file__).with_name("screen.html")


class Show:
    """The temporary company, and Lore watching it in the background."""

    def __init__(self):
        self.lock = threading.RLock()
        self.folder = self.watcher = None
        self.restart()

    def restart(self):
        with self.lock:
            self.close()
            self.folder = tempfile.TemporaryDirectory()
            self.source = build_company(self.folder.name)
            self.merged = self.written = False
            self.running = running = threading.Event()
            running.set()
            self.watcher = threading.Thread(
                target=watch, args=(self.source, lambda time, text: print(f"{time[11:19]}  {text}"),
                                    1, running.is_set), daemon=True)
            self.watcher.start()

    def close(self):
        if self.watcher:
            self.running.clear()
            self.watcher.join()
            self.folder.cleanup()

    def open(self):
        """The database, or None before the first reading has finished."""
        if not last_update(self.source / "lore.db"):
            return None
        return sqlite3.connect(self.source / "lore.db")

    def state(self):
        with self.lock:
            saved = last_update(self.source / "lore.db")
            services = json.loads((self.source / "services.json").read_text(encoding="utf-8"))
            result = {
                "ready": bool(saved),
                "up_to_date": bool(saved) and saved[0] == sources_version(self.source),
                "merged": self.merged, "written": self.written, "message": MESSAGE,
                "services": [{"id": s["id"], "does": s["does"], "record": s["registered_owner"]}
                             for s in services],
                "noticed": [], "questions": [], "setup_started": False,
            }
            db = self.open()
            if db is None:
                return result
            try:
                teams = active_teams(db)
                found = {service: (team, status) for service, team, status in
                         db.execute("SELECT service, team, status FROM ownership")}
                uses = {}
                for move in current_state(db, self.source)["migrations"]:
                    for item in move["moved"]:
                        uses[item["service"]] = {"name": move["to"], "new": True}
                    for item in move["not_moved"]:
                        uses[item["service"]] = {"name": move["from"], "new": False}
                for service in result["services"]:
                    team, status = found[service["id"]]
                    service.update(team=team, status=status, uses=uses.get(service["id"]),
                                   record_is_a_team=service["record"] in teams)
                names = dict(db.execute("SELECT id, name FROM people"))
                result["noticed"] = recent(db, 30)
                result["setup_started"] = bool(db.execute("SELECT 1 FROM setup").fetchone())
                result["questions"] = [
                    {"id": q["id"], "service": q["service"], "team": q["team"], "record": q["record"],
                     "ask": names.get(q["ask"])} for q in open_questions(db) if q["kind"] == "team"]
                result["time"] = db.execute("SELECT time FROM collected").fetchone()[0]
            finally:
                db.close()
            return result

    def service(self, name):
        with self.lock:
            db = self.open()
            if db is None or not db.execute("SELECT 1 FROM services WHERE id = ?", (name,)).fetchone():
                return None
            try:
                found = responsible_team(db, name)["services"][0]
                people = {}
                for who, person, team, active, kind, number in db.execute("""
                    SELECT people.id, name, team, active, kind, pr FROM involvement
                    JOIN people ON people.id = person_id WHERE service = ? ORDER BY pr
                """, (name,)):
                    item = people.setdefault(who, {"name": person, "team": team,
                                                   "here": bool(active), "did": []})
                    item["did"].append({"what": kind, "pr": number, "counts": kind in KNOWS})
                changes = [
                    {"pr": number, "title": title, "date": day, "author": author,
                     "reason": shown_reason(db, name, number)}
                    for number, title, day, author in db.execute("""
                        SELECT number, title, date, name FROM pull_requests
                        LEFT JOIN involvement ON involvement.service = pull_requests.service
                             AND pr = number AND part = 'author'
                        LEFT JOIN people ON people.id = person_id
                        WHERE pull_requests.service = ? ORDER BY number DESC
                    """, (name,))]
                return {**found, "people": list(people.values()), "changes": changes}
            finally:
                db.close()

    def merge(self):
        with self.lock:
            if not self.merged:
                merge_two(self.source)
                self.merged = True

    def write(self):
        with self.lock:
            if self.merged and not self.written:
                write_in_slack(self.source)
                self.written = True

    def settle(self, id_, text):
        """The manager answers a question of the setup."""
        with self.lock, only_one_writer(self.source):
            db, _ = update(self.source)
            try:
                question = next((q for q in open_questions(db) if q["id"] == id_), None)
                if question is None or text not in ("yes", "no"):
                    raise NotAllowed("This question is already closed.")
                answer(db, id_, question["ask"], text)
                after_a_correction(db, self.source)
            finally:
                db.close()

    def begin_setup(self):
        with self.lock, only_one_writer(self.source):
            db, model_ready = update(self.source)
            if model_ready:
                start(db)
            db.close()


def make_handler(show, port):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data, kind="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def from_this_page(self):
            """Other sites that are open in the browser may not use this server."""
            mine = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in mine and (
                origin is None or origin.removeprefix("http://") in mine)

        def do_GET(self):
            if not self.from_this_page():
                return self.reply(403, {})
            if self.path == "/":
                return self.reply(200, PAGE.read_bytes(), "text/html")
            if self.path == "/api/state":
                return self.reply(200, show.state())
            if self.path.startswith("/api/service/"):
                found = show.service(self.path.removeprefix("/api/service/"))
                return self.reply(200 if found else 404, found or {})
            self.reply(404, {})

        def do_POST(self):
            if not self.from_this_page() or self.headers.get("Content-Type") != "application/json":
                return self.reply(403, {})
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            actions = {"/api/merge": show.merge, "/api/slack": show.write,
                       "/api/setup": show.begin_setup, "/api/restart": show.restart,
                       "/api/answer": lambda: show.settle(data.get("id"), data.get("text"))}
            if self.path not in actions:
                return self.reply(404, {})
            try:
                actions[self.path]()
            except NotAllowed as problem:
                return self.reply(409, {"problem": str(problem)})
            self.reply(200, {})

        def log_message(self, *args):
            pass

    return Handler


def model_is_ready():
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as response:
            return any(m["name"] == MODEL for m in json.load(response)["models"])
    except OSError:
        return False


def main():
    if not model_is_ready():
        sys.exit(f"The screen needs the local model. Start Ollama and check that {MODEL} is installed.")
    show = Show()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(show, PORT))
    address = f"http://127.0.0.1:{PORT}"
    print(f"Lore is reading the company. Open {address}\nPress Ctrl+C to stop.", flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        show.close()


if __name__ == "__main__":
    main()
