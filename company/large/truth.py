"""Work out company-wide answers from the truth, without Lore.

    uv run python company/large/truth.py

Lore must never read this file or what it prints.
"""

import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from build_large import create  # noqa: E402
from generate import DETAILED, SHORT  # noqa: E402

# Hand-written pull requests that did not add or fix anything.
NOT_REAL_WORK = {"Format ranking code", "Update retry settings"}


class Truth:
    def __init__(self):
        data = create()
        self.people = {p["id"]: p for p in data["people"]}
        self.services = {s["id"]: s for s in data["services"]}
        self.prs, self.access = data["pull_requests"], data["access"]
        self.active = {who for who, p in self.people.items() if p["active"]}

    def team(self, who):
        return self.people[who]["teams"][-1]["team"] if who in self.active else None

    def real_work(self, pr):
        return pr.get("kind") in ("add", "extend", "fix") or (
            "kind" not in pr and pr["title"] not in NOT_REAL_WORK)

    def wrong_records(self):
        teams = {self.team(who) for who in self.active}
        return {name: s["team"] for name, s in self.services.items()
                if s["registered_owner"] not in teams}

    def left_with_access(self):
        return {(who, role) for role, ids in self.access.items()
                for who in ids if who not in self.active}

    def built_or_fixed_by(self, who):
        return {pr["service"] for pr in self.prs if pr["author"] == who and self.real_work(pr)}

    def can_explain(self):
        """{(service, feature): current people who built, changed, fixed or commented on it}"""
        found = defaultdict(set)
        for pr in self.prs:
            if not pr.get("feature"):
                continue
            who = {r["by"] for r in pr["reviews"] if r["comment"] in DETAILED}
            assert all(r["comment"] in DETAILED + SHORT for r in pr["reviews"])
            if self.real_work(pr):
                who.add(pr["author"])
            found[pr["service"], pr["feature"]] |= who & self.active
        return found

    def main_author_left(self):
        gone, ties = set(), set()
        for service in self.services:
            ranked = Counter(pr["author"] for pr in self.prs if pr["service"] == service).most_common()
            if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
                ties.add(service)
            elif ranked[0][0] not in self.active:
                gone.add(service)
        return gone, ties

    def work_for_others(self, year):
        return Counter(self.team(pr["author"]) for pr in self.prs
                       if pr["date"].year == year and pr["author"] in self.active
                       and self.team(pr["author"]) != self.services[pr["service"]]["team"])


def main():
    truth = Truth()
    print("wrong records:", truth.wrong_records())
    print("left with access:", truth.left_with_access())
    print("built or fixed by kobi:", sorted(truth.built_or_fixed_by("kobi")))
    print("main author left, ties:", *map(sorted, truth.main_author_left()))
    print("work for other teams in 2026:", truth.work_for_others(2026).most_common())
    alone = defaultdict(list)
    for (service, feature), who in sorted(truth.can_explain().items()):
        if len(who) < 2:
            alone[next(iter(who), "nobody")].append(f"{service}: {feature}")
    for who, features in sorted(alone.items()):
        print(f"only {who}:", features)


if __name__ == "__main__":
    main()
