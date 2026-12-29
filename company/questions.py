"""Rules that help the chat to understand a question. The model reads it first, and these correct it."""

import re
from collections import Counter

from lore.answers import KNOWS
from lore.overview import left_with_access, outdated_documents
from lore.search import texts_of, words_of

ENOUGH = 0.5  # of the question must be in a change, before the answer is about that change
LEFT = r"\b(left|quit|no longer works?|(not|don'?t|doesn'?t) work here)\b"
PEOPLE = r"\b(who|people|person|anyone|anybody|someone|employees?|members?|company)\b"
DOCUMENTS = r"\b(docs?|documents?|documentation|wiki|runbooks?|manuals?)\b"
OLD = r"\b(old|outdated|stale|wrong|correct|trust|current|true|up.to.date|out.of.date)\b"
MANY = r"\b(which|what|how many|all|every|other|any) (of (the|our) )?(services?|systems|apps)\b|\beverything\b"
OWNER = r"\b(own|owns|owner|owners|owned|responsible)\b"
NEWS = r"\b(chang\w*|lately|latest|recent\w*|new|news|today|yesterday|week|month|merged?|happened|happening)\b"
WORRY = r"\b((needs?|pay|our|my) .{0,20}attention|risks?|risky|worr\w+|care|dangers?|dangerous|urgent|important|priorit\w+|records?)\b"
ASKS = r"\b(ask|contact|explains?|helps?|knows?|person|please|responsible|review|speak|talk|teams?|tell|understands?|understood)\b"
LINKS = (r"\b(depend\w*|rel(y|ies)|breaks?|stops? working|affect\w*|impact\w*|connect(s|ed|ions?)|upstream|downstream)\b"
         r"|\b(which|what|who|anything|anyone) (other |else )?(services? )?(uses?|calls?|needs?)\b|\bdo(es)? .+ (call|need|use)\b"
         r"|תלוי|מושפע|יושפע|ייפול|יפסיק לעבוד")
WHAT_IT_NEEDS = r"\bwhat (else )?(do|does)\b"
ABOUT_PEOPLE = r"\b(talk|ask|contact|explain|help|knows?|understands?|fix|fixes|responsible|team|why)\b"
MOVED = r"\b(moved?|moving|migrat\w+|switched)\b"
WHO_DID = r"^\W*who (else )?(added|built|changed|created|designed|did|fixed|made|wrote|worked)\b"
BEFORE_NOW = {"introduced": "built it", "extended": "added to it", "fixed": "fixed it",
              "designed": "shaped its design", "reviewed": "reviewed it in depth"}


def asks_about_everyone(question):
    """Some questions are about the whole company, and need no search."""
    text = question.lower()
    if re.search(LEFT, text) and re.search(PEOPLE, text):
        return "left"
    if re.search(DOCUMENTS, text) and re.search(OLD, text):
        return "documents"
    return None


def similar_changes(db, question):
    """The changes that a question describes in its own words, best first.

    A word deep inside a long description can be there by chance, so one word must be in the title or
    the name of the service. One common word of many is not enough either.
    """
    question = re.sub(ASKS, " ", question.lower())  # these say what someone wants, not what it is about
    titles = {(service, number): set(words_of(f"{service} {title}")) for service, number, title in
              db.execute("SELECT service, number, title FROM pull_requests")}
    asked = words_of(question)
    return [close for close in texts_of(db).closest(question)
            if close.covers >= ENOUGH and len(close.words) >= min(2, len(asked)) and titles[close.key] & set(asked)]


def service_by_words(db, question):
    """Without the model: the service whose name or description has a word that no other service has."""
    asked = set(words_of(re.sub(ASKS, " ", question.lower())))
    services = {service: set(words_of(f"{service} {does or ''}")) for service, does in db.execute("SELECT id, does FROM services")}
    common = Counter(word for words in services.values() for word in words)
    fits = {service: sum(common[word] == 1 for word in words & asked) for service, words in services.items()}
    best = sorted(fits, key=fits.get, reverse=True)[:2]
    return best[0] if best and fits[best[0]] and (len(best) == 1 or fits[best[0]] > fits[best[1]]) else None


def correct(db, question, asked):
    """Change what does not fit the words of the question. Return what was done, for the page."""
    text, steps = question.lower(), []
    if kind := not asked["system"] and not asked["person"] and asks_about_everyone(question):
        asked.update(kind=kind, service=None, change=None)
        return [f"The words ask about {'people who left' if kind == 'left' else 'all documents'}"]
    if asked["service"] and not asked["system"] and not asked["person"] and re.search(LINKS, text) \
            and not re.search(ABOUT_PEOPLE, text):
        asked.update(kind="links", change=None)
        return ["The words ask which services need each other"]
    if (asked["kind"] == "state" or re.search(MOVED, text)) and re.search(MANY, text) and not asked["named"]:
        asked.update(kind="state", service=None, change=None)
        return ["The question is about every service"]
    if asked["kind"] in ("explain", "about") and asked["service"] and re.search(OWNER, text):
        asked["kind"] = "team"
        steps.append("The words ask for the owner")
    if asked["named"] or asked["system"] or asked["person"] or asked["team"]:
        return steps
    if asked["kind"] == "why" and asked["change"] and re.search(WHO_DID, text):
        asked["kind"] = "similar"
        return ["The words ask who did it, not why"]
    unclear = (asked["kind"] == "other" or asked["kind"] == "changes" and not re.search(NEWS, text)
               or asked["kind"] == "attention" and not re.search(WORRY, text))
    if not unclear and asked["kind"] not in ("team", "explain"):
        return steps
    if not (close := similar_changes(db, question)):
        return steps
    found = close[0]
    service, number = found.key
    if (unclear or asked["service"] is None) and re.search(OWNER, text):
        asked.update(kind="team", service=service)
        steps.append(f"Compared the words with every change. They fit {service} best")
    elif unclear or asked["service"] is None:
        asked.update(kind="similar", service=service, change=f"{service}#{number}")
        steps.append(f"Compared the words with every change. {service}#{number} is the closest")
    elif asked["service"] != service:
        there = [close.covers for _, close in texts_of(db).search(question) if close.key[0] == asked["service"]]
        if max(there, default=0) < found.covers / 2:
            asked["service"] = service
            steps.append(f"The words of the question are in {service}#{number}, so it is about {service}")
    return steps


def who_did(db, change):
    """[(name, what they did)] for the people here who understand one change, the closest work first."""
    service, number = change.split("#")
    return [(name, BEFORE_NOW[kind]) for name, kind in sorted(db.execute(f"""
        SELECT name, kind FROM involvement JOIN people ON people.id = person_id
        WHERE service = ? AND pr = ? AND active = 1 AND kind IN ({", ".join("?" * len(KNOWS))})
    """, (service, int(number), *KNOWS)), key=lambda row: (row[1] == "reviewed", row[0]))]


def about_left(db, source, join):
    left = [name for name, in db.execute("SELECT name FROM people WHERE active = 0 ORDER BY name")]
    if not left:
        return {"title": "Nobody", "text": "Everyone that I know still works here."}
    access = [f"{found['person']} still has access: {found['access']}." for found in left_with_access(db, source)]
    return {"title": join(left) if len(left) <= 5 else f"{len(left)} people",
            "text": f"{'They do' if len(left) > 1 else 'This person does'} not work here any more."
            + ("" if access else " None of them still has access, in the lists that I can see."),
            "list": access, "proof": ["The HR list", "The access lists"]}


def about_documents(db, source, join):
    old = outdated_documents(db, source)
    if not old:
        return {"title": "I know of no old document", "text": "Nothing in the code says that a document is wrong. "
                "I can only see it when a document names a system that a service has left."}
    return {"title": f"{len(old)} {'document is' if len(old) == 1 else 'documents are'} out of date",
            "text": "The code says something else now. I can only see this for systems that a service has left.",
            "list": [f"\"{found['title']}\": {join(found['why'])}." for found in old]}
