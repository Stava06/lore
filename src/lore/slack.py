"""Read approved public Slack channels, and keep a copy for Lore next to its other sources.

Only the channels that someone named are read, and only when they are public. The copy keeps what
Slack returned. Who wrote a message is decided when it is read, by the email in the HR list.
"""

import fcntl
import html
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lore.collect import read_json

API = "https://slack.com/api/"
TOKEN = Path.home() / ".config" / "lore" / "slack-token"
DAYS = 365  # older messages are not read, and leave the copy
EVERY = 600  # seconds between two readings in the background
WAITS = 5  # how many times to wait when Slack says that we ask too fast
# Joining a channel or changing its topic is not something that a person said.
WRITTEN = {None, "thread_broadcast", "file_share", "me_message"}

HELP = {
    "invalid_auth": "Slack does not accept the token. Run lore slack disconnect, and connect again with a new one.",
    "token_revoked": "The token was cancelled in Slack. Run lore slack disconnect, and connect again with a new one.",
    "account_inactive": "The Slack app was removed.",
    "missing_scope": "The Slack app misses a permission. Compare it with docs/slack-app.yaml.",
    "not_in_channel": "Lore is not in the channel. Write /invite @Lore there.",
    "channel_not_found": "The channel does not exist any more, or is private now.",
}


class SlackProblem(OSError):
    """Slack could not be read. What was read before stays."""


def copy_of(source):
    return source / "slack_live.json"


def links_of(source):
    return source / "slack_people.json"


def status_of(source):
    return source / "slack.status"  # not .json, because it is not a source


def saved_token():
    if token := os.environ.get("LORE_SLACK_TOKEN"):
        return token.strip()
    return TOKEN.read_text(encoding="utf-8").strip() if TOKEN.exists() else None


def save_token(token):
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.unlink(missing_ok=True)
    with open(os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        file.write(token)


def replace(path, data):
    """Write everything or nothing, so that nobody reads half a file."""
    draft = path.with_name(path.name + ".next")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(draft, path)


# --- Asking Slack ---


def call(token, method, **asked):
    request = Request(API + method, urlencode(asked).encode(), {"Authorization": f"Bearer {token}"})
    for _ in range(WAITS):
        try:
            with urlopen(request, timeout=30) as reply:
                found = json.load(reply)
        except HTTPError as problem:
            if problem.code != 429:
                raise SlackProblem(f"Slack answered with error {problem.code}.") from None
            time.sleep(int(problem.headers.get("Retry-After", 30)))
            continue
        except (OSError, ValueError) as problem:
            raise SlackProblem(f"Slack could not be reached: {problem}") from None
        if not found.get("ok"):
            error = found.get("error", "unknown")
            raise SlackProblem(HELP.get(error, f"Slack answered: {error}."))
        return found
    raise SlackProblem("Slack asked Lore to slow down. It will try again later.")


def pages(token, method, key, **asked):
    """Everything, also when Slack returns it in parts."""
    cursor = ""
    while True:
        found = call(token, method, limit=200, **asked, **({"cursor": cursor} if cursor else {}))
        yield from found[key]
        cursor = (found.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return


def find_channels(token, names):
    """Return {id: name}. Refuse a channel that Lore may not read."""
    public = {channel["name"]: channel for channel in pages(
        token, "conversations.list", "channels", types="public_channel", exclude_archived="true")}
    found = {}
    for name in names:
        name = name.lstrip("#").lower()
        if name not in public:
            raise SlackProblem(f"There is no public channel #{name}. Lore does not read private channels.")
        if not public[name].get("is_member"):
            raise SlackProblem(f"Lore is not in #{name}. Write /invite @Lore there, and try again.")
        found[public[name]["id"]] = name
    return found


def by_people(messages):
    return [{"user": m["user"], "ts": m["ts"], "text": m["text"]} for m in messages
            if m.get("user") and m.get("text") and not m.get("bot_id") and m.get("subtype") in WRITTEN]


def read_channel(token, id_, name, before):
    """Every conversation in the channel. Replies are asked for only when there are new ones."""
    known = {(thread["channel_id"], thread["ts"]): thread for thread in before}
    threads = []
    for first in pages(token, "conversations.history", "messages", channel=id_,
                       oldest=f"{time.time() - DAYS * 86400:.6f}"):
        if first.get("thread_ts", first["ts"]) != first["ts"]:
            continue  # a reply that was also sent to the channel. It comes with its own conversation
        thread = {"channel_id": id_, "channel": name, "ts": first["ts"],
                  "replies": first.get("reply_count", 0), "last_reply": first.get("latest_reply")}
        messages = by_people([first])
        if thread["replies"]:
            old = known.get((id_, first["ts"]))
            if old and (old["replies"], old["last_reply"]) == (thread["replies"], thread["last_reply"]):
                messages += [m for m in old["messages"] if m["ts"] != first["ts"]]
            else:
                messages += by_people(m for m in pages(
                    token, "conversations.replies", "messages", channel=id_, ts=first["ts"])
                    if m["ts"] != first["ts"])
        if messages:
            threads.append({**thread, "messages": messages})
    return threads


def read_people(token, threads):
    """Name and email of the people who wrote or were mentioned. Nobody else is kept."""
    needed = {m["user"] for t in threads for m in t["messages"]} | {
        who for t in threads for m in t["messages"] for who in re.findall(r"<@(\w+)", m["text"])}
    return {user["id"]: {"name": user.get("real_name") or user.get("name"),
                         "email": user.get("profile", {}).get("email")}
            for user in pages(token, "users.list", "members") if user["id"] in needed}


# --- The copy ---


def read_slack(source, channels=None):
    """Read the approved channels again. Return how many conversations there are now.

    channels: {id: name}, to approve other channels than before.
    """
    with open(source / "slack.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            token = saved_token()
            if not token:
                raise SlackProblem("There is no Slack token. Run: uv run lore slack connect CHANNEL")
            old = read_json(copy_of(source)) if copy_of(source).exists() else None
            if channels is None and old is None:
                raise SlackProblem("Slack is not connected. Run: uv run lore slack connect CHANNEL")
            channels = channels or old["channels"]
            threads = [thread for id_, name in channels.items()
                       for thread in read_channel(token, id_, name, old["threads"] if old else [])]
            threads.sort(key=lambda thread: float(thread["ts"]))
            new = {"channels": channels, "people": read_people(token, threads), "threads": threads}
        except SlackProblem as problem:
            if copy_of(source).exists():
                replace(status_of(source), {**status(source), "problem": str(problem)})
            raise
        if new != old:  # an unchanged file does not start an update
            replace(copy_of(source), new)
        replace(status_of(source), {
            "read_at": datetime.now().astimezone().isoformat(timespec="seconds"), "problem": None})
        return len(threads)


def status(source):
    """When Slack was last read, and what went wrong since. None when it is not connected."""
    if not copy_of(source).exists():
        return None
    return read_json(status_of(source)) if status_of(source).exists() else {"read_at": None, "problem": None}


def read_when_due(source, every=EVERY):
    """For the background. Several Lores may run, and they share the time of the last reading."""
    if not copy_of(source).exists():
        return
    if status_of(source).exists() and time.time() - status_of(source).stat().st_mtime < every:
        return
    read_slack(source)


def link(source, email, person):
    """Say who a Slack account is, when its email is not the one in the HR list."""
    if person not in {p["id"] for p in read_json(source / "hr.json") if p["active"]}:
        raise SlackProblem(f"{person} does not work here.")
    links = read_json(links_of(source)) if links_of(source).exists() else {}
    replace(links_of(source), {**links, email.strip().lower(): person})


def use_connection_of(connected, source):
    """Let another copy of the company read the same channels, with the same people."""
    if not copy_of(connected).exists():
        raise SlackProblem("Slack is not connected here. Run: uv run lore slack connect CHANNEL")
    for file in (links_of, copy_of):
        if file(connected).exists():
            replace(file(source), read_json(file(connected)))


def disconnect(source):
    for path in (copy_of(source), links_of(source), status_of(source), TOKEN):
        path.unlink(missing_ok=True)


# --- What Lore reads ---


def plain(text, people, channels):
    """Turn Slack's own marks into what a person sees."""
    def show(mark):
        target, _, label = mark[1].partition("|")
        if target.startswith("@"):
            return "@" + (label or people.get(target[1:], {}).get("name") or "someone")
        if target.startswith("#"):
            return "#" + (label or channels.get(target[1:], "channel"))
        if target.startswith("!"):
            return label or "@" + target[1:].split("^")[0]
        return f"{label} ({target})" if label and label not in target else target
    return html.unescape(re.sub(r"<([^<>]+)>", show, text))


def day(ts):
    return datetime.fromtimestamp(float(ts)).date().isoformat()


def read_threads(source):
    """All Slack conversations: those from the file, then those from the connected channels."""
    file, live = source / "slack.json", copy_of(source)
    threads = read_json(file) if file.exists() or not live.exists() else []
    if not live.exists():
        return threads
    saved = read_json(live)
    people, channels = saved["people"], saved["channels"]
    ids = {person["email"].lower(): person["id"] for person in read_json(source / "hr.json") if person["email"]}
    if links_of(source).exists():
        ids |= read_json(links_of(source))

    def writer(user):
        person = people.get(user, {})
        # Never only by name: anyone can choose a name in Slack, and speak for someone else's team.
        return ids.get((person.get("email") or "").lower()) or f"{person.get('name') or 'Someone'} (not in the HR list)"

    return threads + [
        {"date": day(thread["ts"]), "channel": thread["channel"],
         "messages": [{"by": writer(m["user"]), "text": plain(m["text"], people, channels), "date": day(m["ts"])}
                      for m in thread["messages"]]} for thread in saved["threads"]]
