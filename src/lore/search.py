"""Find the changes that a question is about, also when it uses other words.

Two simple searches run side by side. One compares words, and rare words count more. The other
compares meaning, with a small model on this computer. A change that both find comes first.
"""

import json
import math
import re
import urllib.request
from collections import Counter

MODEL = "nomic-embed-text"
URL = "http://localhost:11434/api/embed"
QUESTION, TEXT = "search_query: ", "search_document: "  # this model wants to know which one it reads
LONGEST = 2000  # characters of one change that the model reads
AT_ONCE = 32
SOON = 60  # how slowly a lower place loses its value, the usual number for joining two lists

SKIP = {"the", "and", "for", "how", "who", "what", "why", "with", "does", "was", "are"}


def stem(word):
    """reports, reported and reporting are one word."""
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 4:
            return word[:-len(end)]
    return word


def words_of(text):
    return [stem(word) for word in re.findall(r"[a-z0-9]{2,}", text.lower()) if word not in SKIP]


def by_words(question, texts):
    """The keys of the texts that share words with the question, best first (BM25)."""
    counts = {key: Counter(words_of(text)) for key, text in texts.items()}
    average = sum(map(Counter.total, counts.values())) / max(len(counts), 1) or 1
    points = Counter()
    for word in set(words_of(question)):
        having = [key for key, count in counts.items() if word in count]
        rare = math.log(1 + (len(counts) - len(having) + 0.5) / (len(having) + 0.5))
        for key in having:
            often = counts[key][word]
            points[key] += rare * often * 2.2 / (often + 1.2 * (0.25 + 0.75 * counts[key].total() / average))
    return [key for key, _ in points.most_common()]


def meanings(texts, kind=TEXT):
    """A list of numbers for each text. Texts with a similar meaning get similar numbers."""
    found = []
    for start in range(0, len(texts), AT_ONCE):
        body = {"model": MODEL, "input": [kind + text[:LONGEST] for text in texts[start:start + AT_ONCE]]}
        request = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            found += json.load(response)["embeddings"]
    return found


def by_meaning(meaning, known):
    """[(key, how similar)], best first. The numbers of this model already have length one."""
    return sorted(((key, math.sumprod(meaning, other)) for key, other in known.items()), key=lambda pair: -pair[1])


def together(*lists):
    """Join ordered lists. High places in several lists win."""
    points = Counter()
    for keys in lists:
        for place, key in enumerate(keys):
            points[key] += 1 / (SOON + place)
    return [key for key, _ in points.most_common()]
