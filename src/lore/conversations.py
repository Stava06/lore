"""Find Slack conversations that may explain a change."""

import math
import re
from datetime import date, timedelta

MOST = 5
BEFORE, AFTER = timedelta(days=14), timedelta(days=3)
# Words that appear in many changes and say nothing about the subject.
COMMON = {"with", "from", "that", "this", "when", "what", "they", "them", "have", "more", "into",
          "only", "than", "then", "after", "before", "customer", "customers", "service",
          "change", "remove", "support", "update", "every", "another", "about", "their"}


def subject_words(text):
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in COMMON}


def text_of(thread):
    return " ".join(message["text"] for message in thread["messages"]).lower()


def about_the_words(threads, words):
    """Conversations that contain at least half of the words."""
    needed = math.ceil(len(words) / 2)
    scored = [(sum(word in text_of(thread) for word in words), thread) for thread in threads]
    best = max((score for score, _ in scored), default=0)
    return [thread for score, thread in scored if score == best and score >= max(needed, 1)]


def around_the_change(threads, day, people, subject):
    """What the people involved wrote about the same subject, close to the change."""
    day, words = date.fromisoformat(day), subject_words(subject)
    return [
        thread for thread in threads
        if day - BEFORE <= date.fromisoformat(thread["date"]) <= day + AFTER
        and people & {message["by"] for message in thread["messages"]}
        and any(word in text_of(thread) for word in words)]


def show(close, others, names):
    """Return (conversations, all shown). Those close to a change come first."""
    ordered = [thread for group in (close, others)
               for thread in sorted(group, key=lambda t: t["date"], reverse=True)]
    unique = list({(t["date"], t["channel"], text_of(t)): t for t in ordered}.values())
    return [{"date": t["date"], "channel": t["channel"],
             "messages": [{"by": names.get(m["by"], m["by"]), "text": m["text"]}
                          for m in t["messages"]]} for t in unique[:MOST]], len(unique) <= MOST
