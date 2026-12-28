"""Find the changes that a question is about, also when no change has all of its words.

Rare words count more than common ones, and "reports" is the same word as "report". There is no model
here. Whoever asks can add other words for the same thing, such as "authentication" for "login".
"""

import math
import re
from collections import Counter
from typing import NamedTuple

OTHER_WORD = 0.4  # how much a word counts that was not in the question itself
MOST = 5  # changes that are only close to the question
CLOSE = 0.5  # of the points of the best one

SKIP = set("""a about all am an and any are as at be been but by can could did do does for from get gets got had has have
he help her him his how i if in is it its me my need no not of off on or our out she should so some someone somebody
that the their them then there these they this those to up us was we were what when where which who whom whose why
will with would you your""".split())


class Found(NamedTuple):
    key: tuple
    covers: float  # how much of the question this change has. 1 is every word, and rare words count more
    words: tuple  # the words that it has
    other: tuple  # the other words that it has


def stem(word):
    """reports, reported and reporting are one word."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    for end in ("ing", "ed"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[:-len(end)]
            if word[-1] == word[-2] and word[-1] not in "ls":  # stopped, stop
                word = word[:-1]
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def words_of(text):
    """{stem: the word as it was written}"""
    return {stem(word): word for word in split(text)}


def split(text):
    return [word for word in re.findall(r"[a-z0-9]{2,}", text.lower()) if word not in SKIP]


class Texts:
    """Texts that are ready to be searched. {key: (what people wrote, code)}"""

    def __init__(self, texts):
        self.counts = {key: Counter(map(stem, split(text))) for key, (text, _) in texts.items()}
        self.code = {key: code for key, (_, code) in texts.items()}
        self.length = {key: count.total() for key, count in self.counts.items()}
        self.average = sum(self.length.values()) / max(len(texts), 1) or 1

    def having(self, word, written):
        """{key: how much the word counts there}. The code matters only when no person wrote the word."""
        found = {key: count[word] for key, count in self.counts.items() if word in count}
        if found:
            return {key: often * 2.2 / (often + 1.2 * (0.25 + 0.75 * self.length[key] / self.average))
                    for key, often in found.items()}
        return {key: 1 for key, code in self.code.items() if len(written) > 3 and written in code}

    def search(self, question, others=()):
        """Every change that has a word of the question, best first (BM25)."""
        own = words_of(question)
        other = {word: written for text in others for word, written in words_of(text).items() if word not in own}
        points, covered, has = Counter(), Counter(), {}
        everything = 0
        for word, written in [*own.items(), *other.items()]:
            having = self.having(word, written)
            rare = math.log(1 + (len(self.counts) - len(having) + 0.5) / (len(having) + 0.5))
            everything += rare * (word in own)
            for key, value in having.items():
                points[key] += rare * value * (1 if word in own else OTHER_WORD)
                covered[key] += rare * (word in own)
                has.setdefault(key, ([], []))[word not in own].append(written)
        return [(value, Found(key, covered[key] / everything if everything else 0, *map(tuple, has[key])))
                for key, value in sorted(points.items(), key=lambda pair: -pair[1])]

    def closest(self, question, others=()):
        """The few changes that fit clearly better than the rest."""
        found = self.search(question, others)
        return [close for points, close in found[:MOST] if points >= CLOSE * found[0][0]]


def texts_of(db):
    """Every pull request that Lore has. The code is apart, because one long change has every word."""
    return Texts({(service, number): (text.replace((change or "").lower(), " ") if change else text, (change or "").lower())
                  for service, number, change, text in db.execute(
                      "SELECT service, number, change, text FROM pull_requests ORDER BY date DESC, number DESC")})
