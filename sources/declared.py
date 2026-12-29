"""Which folders are services, by what the project itself says.

Two files say it: a Compose file names the services and where each one is built, and a Dockerfile
builds the folder that it is in. A project that has neither is split by its pull requests alone.
"""

import re
from posixpath import dirname, normpath

import yaml

COMPOSE = re.compile(r"(^|/)(docker-)?compose[\w.-]*\.ya?ml$")
SHARED = ("libs", "lib", "packages", "pkg", "shared")  # folders whose subfolders are used by the services
NOT_A_SERVICE = re.compile(r"(^|/)(\.[^/]+|docker|deploy|ci|build|tests?|examples?|docs?)(/|$)", re.I)


def read_compose(text):
    """{name: what the Compose file says about it}, or nothing when it cannot be read."""
    try:
        services = (yaml.safe_load(text) or {}).get("services")
    except (yaml.YAMLError, AttributeError):
        return {}
    return {str(name): about for name, about in services.items() if isinstance(about, dict)} if isinstance(services, dict) else {}


def inside(folder, others):
    return any(folder.startswith(f"{other}/") for other in others)


def folder_of(name, build, compose, folders, shared):
    """The folder that holds the code of one Compose service, or None when it is not clear.

    shared: the folders from which more than one service is built. Then the folder says nothing.
    """
    build = build if isinstance(build, dict) else {"context": build}
    context = normpath(f"{dirname(compose) or '.'}/{build.get('context') or '.'}")
    if context not in (".", *shared) and context in folders:
        return context
    beside = normpath(f"{context}/{dirname(str(build.get('dockerfile') or ''))}")
    if beside not in (".", context) and beside in folders:
        return beside
    args = build.get("args") or {}
    args = args.values() if isinstance(args, dict) else [str(arg).partition("=")[2] for arg in args]
    for word in (name, *map(str, args)):
        same = [folder for folder in folders if folder == word or folder.endswith(f"/{word}")]
        same = [folder for folder in same if not inside(folder, same)]
        if len(same) == 1:
            return same[0]
    return None


def declared_services(files, read):
    """{folder: name of the service}. read: gives the text of one of the files."""
    folders = {"/".join(parts[:depth]) for parts in (file.split("/")[:-1] for file in files)
               for depth in range(1, len(parts) + 1)}
    found = {}
    for compose in sorted(file for file in files if COMPOSE.search(file)):
        builds = {name: about["build"] for name, about in read_compose(read(compose)).items() if about.get("build")}
        contexts = [normpath(f"{dirname(compose) or '.'}/{(build if isinstance(build, str) else build.get('context')) or '.'}")
                    for build in builds.values()]
        shared = {context for context in contexts if contexts.count(context) > 1}
        for name, build in builds.items():
            folder = folder_of(name, build, compose, folders, shared)
            if folder and name not in found.values():
                found.setdefault(folder, name)
    for file in sorted(files):
        folder = dirname(file)
        if file.endswith("/Dockerfile") and not NOT_A_SERVICE.search(folder) and folder not in found \
                and not inside(folder, found) and any(other.startswith(f"{folder}/") and other != file for other in files):
            found[folder] = folder.split("/")[-1]
    if found:  # without services, a folder called "lib" says nothing
        for folder in sorted(folders):
            parent, _, name = folder.partition("/")
            if parent in SHARED and name and "/" not in name and folder not in found:
                found[folder] = name
    # A name must be one service, and a service is not a part of another one.
    names = list(found.values())
    return {folder: name if names.count(name) == 1 else folder.replace("/", "-")
            for folder, name in found.items() if not inside(folder, found)}
