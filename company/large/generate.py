"""Generate the everyday work that surrounds the hand-written stories.

The same seed always gives the same company.
"""

import random
from datetime import date, timedelta

TODAY = date(2026, 12, 1)
START = date(2025, 1, 6)
PREFIX = {"Checkout": "CHK", "Payments": "PAY", "Invoicing": "INV", "Identity": "IDN",
          "Messaging": "MSG", "Search": "SRC", "Reports": "REP", "Catalog": "CAT",
          "Integrations": "INT", "Platform": "PLT", "Mobile": "MOB"}

SHORT = ["Looks good", "LGTM", "Nice", "Approved", "Looks good to me"]
DETAILED = [
    "What happens when the list is empty?",
    "Please add a test for a customer with two languages.",
    "This runs for every request. Can we do it once and keep the result?",
    "Split this into two steps, so that a failure in the second does not undo the first.",
    "The name is confusing. The support team calls it something else.",
    "Move the check before the save, or we store bad data.",
    "I would do this in the background and show the result later.",
    "Old customers do not have this field. Use a default value.",
    "Log the customer id here, it helped us last time.",
]
EXTEND = ["support several languages", "allow longer names", "add a daily limit",
          "work for large customers", "show who made the change", "allow undo",
          "add a filter by date", "support archived items"]
FIX = ["when the value is empty", "for customers in another time zone",
       "when two people save together", "after the name is changed",
       "for very old customers", "when the page is refreshed"]
WHY = ["Asked for by three customers.", "Support gets this question every week.",
       "Needed before the next release.", "Follow-up to last month's change.", "", "", ""]
TICKET = ["Customers ask for better {f}", "{F} does not do enough", "Improve {f}"]
BUG = ["{F} is wrong for some customers", "Problem with {f}", "A customer complained about {f}"]
CHAT = [
    ("Is anyone else seeing slow answers from {s}?", "It was a deployment, fine now."),
    ("Who can review my change in {s}?", "I'll look after lunch."),
    ("Does {s} have a test environment?", "Yes, the same address with -test."),
    ("The {f} page looks strange in Safari.", "Known, there is a ticket."),
    ("Can we show {f} in the next demo?", "Sure, it is ready."),
    ("How do I run {s} on my laptop?", "The README is up to date, start there."),
]


def team_on(person, day):
    for team in person["teams"]:
        if team["from"] <= day and ("to" not in team or day < team["to"]):
            return team["team"]
    return None


def code(name, extras, fixed):
    lines = [f"def {name}(customer, items):"]
    if fixed:
        lines += ["    if not items:", "        return []"]
    lines += [f"    items = {extra}(customer, items)" for extra in extras]
    return "\n".join([*lines, f"    return apply_{name}(customer, items)", ""])


class Generator:
    def __init__(self, people, services, seed=7):
        self.random = random.Random(seed)
        self.people, self.services = people, services
        self.developers = [p for p in people if "Developer" in p["role"] or p["role"] == "Team Lead"]
        self.asking = [p for p in people if p not in self.developers and "Manager" not in p["role"]]
        self.asking += [p for p in people if p["role"] == "Product Manager"]
        self.pull_requests, self.tickets = [], []
        self.next_ticket = dict.fromkeys(PREFIX, 100)

    def members(self, team, day):
        return [p["id"] for p in self.developers if team_on(p, day) == team]

    def ticket(self, team, day, titles, feature):
        created = day - timedelta(days=self.random.randint(3, 25))
        number = self.next_ticket[team] = self.next_ticket[team] + 1
        title = self.random.choice(titles).format(f=feature, F=feature.capitalize())
        self.tickets.append({
            "id": f"{PREFIX[team]}-{number}", "team": team, "created": created,
            "requested_by": self.random.choice(self.asking)["id"],
            "title": title, "description": self.random.choice(WHY)})
        return self.tickets[-1]["id"]

    def everyday(self, service):
        pick = self.random
        count = service.get("everyday", pick.randint(9, 13))
        days = sorted(START + timedelta(days=pick.randrange((TODAY - START).days)) for _ in range(count))
        state, timeout = {}, 30
        for day in days:
            team = service["team"]
            if pick.random() < 0.12:  # Now and then another team changes it.
                team = pick.choice(sorted(PREFIX))
            author = pick.choice(self.members(team, day))
            new = [f for f in service["features"] if f not in state]
            files, settings, ticket = {}, {}, None

            if new and (not state or pick.random() < 0.5):
                feature = new[0]
                state[feature] = {"extras": [], "fixed": False}
                kind, title, titles = "add", f"Add {feature}", TICKET
            else:
                feature = pick.choice(sorted(state))
                kind = pick.choice(["extend", "extend", "fix", "fix", "clean", "timeout"])
                if kind == "fix" and state[feature]["fixed"]:
                    kind = "extend"
                if kind == "clean" and not state[feature]["extras"]:
                    kind = "timeout"
            name = feature.replace(" ", "_").replace("-", "_")
            if kind == "extend":
                what = pick.choice(EXTEND)
                state[feature]["extras"].append(what.replace(" ", "_"))
                title, titles = f"{feature.capitalize()}: {what}", TICKET
            elif kind == "fix":
                state[feature]["fixed"] = True
                title, titles = f"Fix {feature} {pick.choice(FIX)}", BUG
            elif kind == "clean":
                state[feature]["extras"].pop(0)
                title, titles = pick.choice(["Remove unused code", f"Tidy {feature}", "cleanup"]), None
            elif kind == "timeout":
                timeout = pick.choice([n for n in range(5, 125, 5) if n != timeout])
                settings = {"timeout": timeout}
                title, titles = "Change timeout", None
            if kind != "timeout":
                files = {f"{name}.py": code(name, **state[feature])}
            if titles and pick.random() < 0.85:
                ticket = self.ticket(team, day, titles, feature)

            others = [m for m in self.members(service["team"], day) if m != author]
            reviewer = pick.choice(others)
            comment = pick.choice(DETAILED if titles and pick.random() < 0.45 else SHORT)
            self.pull_requests.append({
                "service": service["id"], "date": day, "author": author, "title": title,
                "ticket": ticket, "description": pick.choice(WHY), "files": files,
                "settings": settings, "reviews": [{"by": reviewer, "comment": comment}],
                # For checking answers only. The build never writes these two.
                "feature": None if kind == "timeout" else feature, "kind": kind})

    def slack(self, count):
        found = []
        for _ in range(count):
            day = START + timedelta(days=self.random.randrange((TODAY - START).days))
            here = [p["id"] for p in self.people if team_on(p, day)]
            service = self.random.choice([s for s in self.services if s["features"]])
            question, reply = self.random.choice(CHAT)
            first, second = self.random.sample(here, 2)
            values = {"s": service["id"], "f": self.random.choice(service["features"])}
            found.append({
                "date": day, "channel": self.random.choice(["engineering", "help", "releases"]),
                "messages": [{"by": first, "text": question.format(**values)},
                             {"by": second, "text": reply}]})
        return found

    def documents(self):
        return [{
            "title": f"{feature.capitalize()} in {service['id']}",
            "last_updated": START + timedelta(days=self.random.randrange(600)),
            "text": f"{service['does']}. Customers can change {feature} on the settings page. "
                    f"Changes appear within a few minutes."}
            for service in self.services for feature in service["features"][:1]]
