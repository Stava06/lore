"""Which service needs which. Every link comes from a line in the newest merged code.

There is no model here, and no guess. A link is one of these:

    call     the address of another service, in the code or in a Compose file
    start    a Compose file says that the other service must start first
    import   a file of another service that the code uses
    event    one service tells that something happened, and the other one listens

Lore cannot see an address or a name of an event that is put together while the program runs.
"""

import re
import subprocess
import sys
from collections import defaultdict
from functools import cache
from pathlib import PurePosixPath
from posixpath import normpath

import yaml

from lore.repos import files_of, git, merged

# --- Addresses and imports, one line at a time ---

LINES = (r"""://|^[[:space:]]*(#[[:space:]]*include[[:space:]]*"|from[[:space:]]|import[[:space:]])|:[0-9]{2,5}["'/,]"""
         r"""|(HOST|ADDR|RESS|URL|host|addr|ress|url)["']?[[:space:]]*[:=][[:space:]]*["']?[a-z0-9-]+["',]*[[:space:]]*$""")
INCLUDE = re.compile(r'\s*#\s*include\s*"([^"]+)"')
IMPORT = re.compile(r"\s*(?:from\s+([a-zA-Z_][\w.]*)\s+import\b|import\s+([a-zA-Z_][\w.]*))")
# A name with a public ending, like github.com, is not a service of the company.
END = r"(?:\.(?:internal|local|svc)\b[\w.]*)?(?![\w.-])"
ADDRESS = re.compile(rf"\b(?:https?|grpcs?|wss?|tcp|amqps?)://([a-z0-9][a-z0-9-]*){END}")
PORT = re.compile(r"""(?:^|["'\s,=])([a-z0-9][a-z0-9-]*):\d{2,5}(?![\w.:])""")
HOST = re.compile(r"""(?:host|addr|address|url)["']?\s*[:=]\s*["']?([a-z0-9][a-z0-9-]*)["',]*\s*$""", re.I)
C_FILE = re.compile(r"\.(c|cc|cpp|cxx|cu|cuh|h|hh|hpp|m|mm|cl|comp|glsl|metal)$")
C_ITSELF = {f"{name}.h" for name in "assert ctype errno float inttypes limits locale math signal stdarg stdbool stddef "
            "stdint stdio stdlib string strings time unistd".split()}
COMMENT = re.compile(r"\s*(#(?!\s*include)|//|/?\*|<!--|;|--)")
TEST = re.compile(r"(^|/)(tests?/|test[_-])|[_.-]tests?\.")
COMPOSE = re.compile(r"(^|/)(docker-)?compose[\w.-]*\.ya?ml$")
LONGEST = 160  # characters of one line


@cache
def kind_of_pattern():
    """-P finds the same lines five times faster, but not every Git was built with it."""
    built = subprocess.run(["git", "grep", "--no-index", "-qP", "x", "--", __file__], capture_output=True)
    return "-P" if built.returncode == 0 else "-E"


def lines_of(repo, pattern, *options):
    """Yield (file, line number, text) for the matching lines of the newest code, and the lines that options add."""
    commit = merged(repo)
    found = commit and git(repo, "grep", "-nzI", kind_of_pattern(), *options, "-e", pattern, commit, "--", ".", ":!*.md", ":!*.lock")
    for line in (found or "").split("\n"):
        if line.count("\0") >= 2:  # not the line between two groups
            file, number, text = line.removeprefix(f"{commit}:").split("\0", 2)
            yield file, int(number), text


def full_name(service, file):
    """An imported project has a service for each folder, so src-models/a.cpp was src/models/a.cpp."""
    return PurePosixPath(*service.split("-"), file).as_posix()


def owner_of(path, service, file, places):
    """The one other service that has this file, or None when it is not clear."""
    having = places.get(PurePosixPath(path).name, set())
    beside = normpath(f"{PurePosixPath(full_name(service, file)).parent}/{path}")
    path = re.sub(r"^(\.\.?/)+", "", path)
    # The file that the path really points to, or else every file with this ending.
    found = {where for where, name in having if full_name(where, name) == beside} or {
        where for where, name in having if f"/{full_name(where, name)}".endswith(f"/{path}")}
    return next(iter(found)) if len(found) == 1 and service not in found else None


def called_in(text, services, service=None):
    """The other services whose address is in this text."""
    names = [*ADDRESS.findall(text), *PORT.findall(text), *HOST.findall(text)]
    return [name for name in dict.fromkeys(names) if name in services and name != service]


def needed_in(service, file, text, services, places):
    """(kind, the service that one line needs), or None."""
    if COMMENT.match(text):
        return None
    if C_FILE.search(file) and (found := INCLUDE.match(text)):
        needs = None if found[1] in C_ITSELF else owner_of(found[1], service, file, places)
        return needs and ("import", needs)
    if file.endswith(".py") and (found := IMPORT.match(text)):
        module = found[1] or found[2]
        if module.partition(".")[0] in sys.stdlib_module_names:
            return None
        path = module.replace(".", "/")
        # stock_pb2 is made from stock.proto when the code is built.
        made = re.sub(r"_pb2(_grpc)?$", ".proto", path)
        needs = owner_of(made if made != path else f"{path}.py", service, file, places)
        return needs and ("import", needs)
    needs = next(iter(called_in(text, services, service)), None)
    return needs and ("call", needs)


# --- Compose files ---


def settings_in(about):
    """The settings that a Compose service gets, as "NAME=value"."""
    given = about.get("environment") or {}
    given = [f"{name}={value}" for name, value in given.items()] if isinstance(given, dict) else list(map(str, given))
    command = about.get("command") or []
    return [*given, *(map(str, command) if isinstance(command, list) else [str(command)])]


def links_in_compose(text, services):
    """Yield (service, needs, kind, line number, the line). The settings live outside the folder of the service."""
    try:
        data = yaml.safe_load(text)
        known = {str(name): about for name, about in data["services"].items() if isinstance(about, dict)}
    except (yaml.YAMLError, TypeError, KeyError, AttributeError):
        return
    lines = text.split("\n")
    for service, about in known.items():
        if service not in services:
            continue
        start = next((number for number, line in enumerate(lines) if re.match(rf"\s+[\"']?{re.escape(service)}[\"']?\s*:", line)), 0)

        def line_with(word):
            numbers = [*range(start, len(lines)), *range(start)]
            return next((number for number in numbers if word in lines[number]), start)
        for setting in settings_in(about):
            for needs in called_in(setting, services, service):
                number = line_with(setting.partition("=")[2] or setting)
                yield service, needs, "call", number + 1, lines[number]
        for needs in map(str, about.get("depends_on") or ()):
            if needs in services and needs != service:
                yield service, needs, "start", start + 1, lines[start]


# --- Events ---

TELLS = re.compile(r"\b[\w.]*?(?:publish|emit|produce|send|dispatch|enqueue)\w*\s*\(", re.I)
HEARS = re.compile(r"\b[\w.]*?(?:subscrib|listen|consum|queue_bind|bind_queue)\w*\s*\(", re.I)
# Only a name such as order.paid or order-paid. One word can be anything.
EVENT = re.compile(r"""["']([A-Za-z]\w*(?:[.:-]\w+)+)["']""")
NOT_EVENTS = re.compile(r"^(utf|iso|us)-|^node:|\.(json|ya?ml|txt|csv|md|html?|css|[jt]sx?|py|go|java|c|cpp|h|sh|log|png|jpe?g|svg|pdf|com|org|net|io)$", re.I)
AFTER = 8  # lines of one call


def inside_call(text, start):
    """The text between the brackets of a call. start: right after the first bracket."""
    depth = 1
    for place in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[place], 0)
        if depth == 0:
            return text[start:place]
    return text[start:]


def events_in(repo):
    """Yield (does it listen, name of the event, file, line number, text) for every call that names an event."""
    parts, last = [], None
    for file, number, text in lines_of(repo, r"(publish|emit|produce|send|dispatch|enqueue|subscrib|listen|consum|queue_bind"
                                       r"|bind_queue)[[:alnum:]_]*[[:space:]]*\(", "-i", f"-A{AFTER}"):
        if last != (file, number - 1):
            parts.append((file, number, []))
        parts[-1][2].append("" if COMMENT.match(text) else text)
        last = file, number
    for file, first, lines in parts:
        text = "\n".join(lines)
        for listens, call in ((False, TELLS), (True, HEARS)):
            for found in call.finditer(text):
                for name in EVENT.finditer(inside_call(text, found.end())):
                    place = text.count("\n", 0, found.end() + name.start())
                    if not NOT_EVENTS.search(name[1]):
                        yield listens, name[1], file, first + place, lines[place]


def event_links(repos, services):
    """Yield (service, needs, event, file, line number, text) for each service that listens to another one."""
    told, heard = defaultdict(set), defaultdict(dict)
    for service in sorted(services):
        for listens, event, file, number, text in events_in(repos / service):
            if TEST.search(file):
                continue
            if listens:
                heard[event].setdefault(service, (file, number, text))
            else:
                told[event].add(service)
    # An event can be saved first and sent later by a loop, and then no call that sends names it.
    # When only one other service in the whole company names the event, it can only come from there.
    alone = {event for event, listeners in heard.items() if not told[event] - set(listeners)}
    if alone:
        names = "|".join(f"[\"']{re.escape(event)}[\"']" for event in sorted(alone))
        mentions = defaultdict(set)
        for service in sorted(services):
            for file, _, text in lines_of(repos / service, names):
                if not TEST.search(file) and not COMMENT.match(text):
                    for event in EVENT.findall(text):
                        mentions[event].add(service)
        for event in alone:
            others = mentions[event] - set(heard[event])
            if len(others) == 1:
                told[event] |= others
    for event, listeners in sorted(heard.items()):
        for service, (file, number, text) in sorted(listeners.items()):
            for needs in sorted(told[event] - {service}):
                yield service, needs, event, file, number, text


# --- All of them ---


def find_links(db, repos):
    """Save each link once, with one line that proves it and how many lines there are."""
    services = {service for service, in db.execute("SELECT id FROM services")}
    places, found = defaultdict(set), defaultdict(list)
    for service in services:
        for file in files_of(repos / service).splitlines():
            places[PurePosixPath(file).name].add((service, file))

    def add(service, needs, kind, about, where, file, number, text):
        found[service, needs, kind, about].append((bool(TEST.search(file)), f"{where}/{file}", number, text.strip()[:LONGEST]))
    for service in sorted(services):
        for file, number, text in lines_of(repos / service, LINES):
            if not COMPOSE.search(file) and (link := needed_in(service, file, text, services, places)):
                add(service, link[1], link[0], "", service, file, number, text)
        for file in files_of(repos / service).splitlines():
            if COMPOSE.search(file):
                text = git(repos / service, "show", f"{merged(repos / service)}:{file}") or ""
                for who, needs, kind, number, line in links_in_compose(text, services):
                    add(who, needs, kind, "", service, file, number, line)
    for service, needs, event, file, number, text in event_links(repos, services):
        add(service, needs, "event", event, service, file, number, text)
    for (service, needs, kind, about), lines in sorted(found.items()):
        if kind == "start" and (service, needs, "call", "") in found:
            continue  # the call says more
        _, file, number, text = min(lines)  # a test proves less than the code itself
        db.execute("INSERT INTO links VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (service, needs, kind, about, f"{file}:{number}", text, len(lines)))


def all_links(db):
    return [dict(zip(("service", "needs", "kind", "event", "line", "text", "times"), row))
            for row in db.execute("SELECT * FROM links ORDER BY service, needs, kind, event")]


def reached(links, start):
    """{service: the way to it} for everything that needs this service, also through others. The shortest way wins."""
    pairs = sorted({(link["service"], link["needs"]) for link in links})
    ways, now = {start: [start]}, [start]
    while now:
        following = []
        for service, needs in pairs:
            if needs in now and service not in ways:
                ways[service] = [*ways[needs], service]
                following.append(service)
        now = following
    del ways[start]
    return ways
