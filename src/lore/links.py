"""Which service needs which. Every link comes from a line in the newest merged code.

There is no model here, and no guess: a link is the address of another service, or a file of another
service that the code imports. Lore cannot see a link that goes through a message queue, or an
address that is put together while the program runs.
"""

import re
import sys
from collections import defaultdict
from pathlib import PurePosixPath
from posixpath import normpath

from lore.repos import files_of, git, merged

LINES = r'://|^[[:space:]]*#[[:space:]]*include[[:space:]]*"|^[[:space:]]*(from|import)[[:space:]]'
INCLUDE = re.compile(r'\s*#\s*include\s*"([^"]+)"')
IMPORT = re.compile(r"\s*(?:from\s+([a-zA-Z_][\w.]*)\s+import\b|import\s+([a-zA-Z_][\w.]*))")
# A name with a public ending, like github.com, is not a service of the company.
ADDRESS = re.compile(r"\b(?:https?|grpcs?|wss?|tcp|amqps?)://([a-z0-9][a-z0-9-]*)(?:\.(?:internal|local|svc)\b[\w.]*)?(?![\w.-])")
C_FILE = re.compile(r"\.(c|cc|cpp|cxx|cu|cuh|h|hh|hpp|m|mm|cl|comp|glsl|metal)$")
C_ITSELF = {f"{name}.h" for name in "assert ctype errno float inttypes limits locale math signal stdarg stdbool stddef "
            "stdint stdio stdlib string strings time unistd".split()}
COMMENT = re.compile(r"\s*(#(?!\s*include)|//|/?\*|<!--|;|--)")
TEST = re.compile(r"(^|/)(tests?/|test[_-])|[_.-]tests?\.")
LONGEST = 160  # characters of one line


def lines_of(repo):
    """Yield (file, line number, text) for the lines that can hold a link."""
    commit = merged(repo)
    found = commit and git(repo, "grep", "-nIE", LINES, commit, "--", ".", ":!*.md")
    for line in (found or "").splitlines():
        file, number, text = line.removeprefix(f"{commit}:").split(":", 2)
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


def needed_in(service, file, text, services, places):
    """The service that one line needs, or None."""
    if COMMENT.match(text):
        return None
    if C_FILE.search(file) and (found := INCLUDE.match(text)):
        return None if found[1] in C_ITSELF else owner_of(found[1], service, file, places)
    if file.endswith(".py") and (found := IMPORT.match(text)):
        module = found[1] or found[2]
        if module.partition(".")[0] in sys.stdlib_module_names:
            return None
        return owner_of(module.replace(".", "/") + ".py", service, file, places)
    return next((name for name in ADDRESS.findall(text) if name in services and name != service), None)


def find_links(db, repos):
    """Save each link once, with one line that proves it and how many lines there are."""
    services = {service for service, in db.execute("SELECT id FROM services")}
    places = defaultdict(set)
    for service in services:
        for file in files_of(repos / service).splitlines():
            places[PurePosixPath(file).name].add((service, file))
    for service in sorted(services):
        found = defaultdict(list)
        for file, number, text in lines_of(repos / service):
            if needs := needed_in(service, file, text, services, places):
                found[needs].append((bool(TEST.search(file)), file, number, text.strip()[:LONGEST]))
        for needs, lines in sorted(found.items()):
            _, file, number, text = min(lines)  # a test proves less than the code itself
            db.execute("INSERT INTO links VALUES (?, ?, ?, ?, ?, ?)", (service, needs, file, number, text, len(lines)))


def all_links(db):
    return {(service, needs): {"line": f"{service}/{file}:{number}", "text": text, "times": times}
            for service, needs, file, number, text, times in db.execute("SELECT * FROM links ORDER BY service, needs")}


def reached(links, start):
    """{service: the way to it} for everything that needs this service, also through others. The shortest way wins."""
    ways, now = {start: [start]}, [start]
    while now:
        following = []
        for service, needs in sorted(links):
            if needs in now and service not in ways:
                ways[service] = [*ways[needs], service]
                following.append(service)
        now = following
    del ways[start]
    return ways
