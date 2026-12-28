"""The chat answers only from what Lore knows, and only this computer's own page may use it."""

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from test_server import NOTHING_SAID, fake_model

from lore import gaps

sys.path.insert(0, str(Path(__file__).parent.parent / "company"))

import chat  # noqa: E402

from tests.helpers import Repo  # noqa: E402


def fake_gap(model, system, case, schema):
    if system == gaps.PICK:
        return {"number": next((int(number) for number, text in case["sentences"].items()
                                if "woke customers" in text or "no longer supported" in text), 0)}
    if system == gaps.JUDGE:
        return {"because": "", "verdict": "reason"}
    return {"change": case["change"]["title"] if "change" in case else "Add quiet hours"}


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.route = {}
        for target, options in (("lore.understand.understand", {"side_effect": fake_model}),
                                ("lore.statements.read_thread", {"return_value": NOTHING_SAID}),
                                ("lore.gaps.ask", {"side_effect": fake_gap}),
                                ("chat.ask", {"side_effect": lambda *_: self.route}),
                                ("builtins.print", {})):
            patcher = patch(target, **options)
            patcher.start()
            self.addCleanup(patcher.stop)
        show = chat.Show()
        self.addCleanup(show.close)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = self.server.server_port
        self.server.RequestHandlerClass = chat.make_handler(show, self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, method, path, data=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(data or {}),
                           {"Content-Type": "application/json", **headers})
        reply = connection.getresponse()
        return reply.status, reply.read()

    def state(self):
        """Wait until Lore has read the last change by itself."""
        for _ in range(150):
            state = json.loads(self.send("GET", "/api/state")[1])
            if state["up_to_date"]:
                return state
            time.sleep(0.2)
        self.fail("Lore did not update")

    def ask(self, kind, service="none", change="none", words="", question="a question", before=None):
        self.route = {"kind": kind, "service": service, "change": change, "words": words}
        return json.loads(self.send("POST", "/api/ask", {"question": question, "before": before})[1])

    def test_a_question_about_a_file_needs_no_model(self):
        self.state()
        answer = self.ask("other", question="Who should I ask about export.py?")
        self.assertEqual(answer["title"], "Dana Cohen")
        self.assertIn("reports-api/export.py", answer["text"])
        self.assertEqual({step["by"] for step in answer["steps"]}, {"code"})
        self.assertEqual(json.loads(self.send("GET", "/api/back")[1]), {})  # only for a real project

    def test_the_whole_story(self):
        self.state()
        team = self.ask("team", "reports-api")
        self.assertEqual(team["title"], "Reports")
        self.assertIn('"Growth"', team["record"])

        person = self.ask("explain", "reports-api")
        self.assertEqual(person["title"], "Dana Cohen")
        self.assertIn("Amir Katz", person["record"])
        self.assertNotIn("Amir Katz", person["text"])

        nobody = self.ask("explain", "billing-api")
        self.assertIn("This is about billing-api.", nobody["text"])
        self.assertIn("the Billing team", nobody["text"])

        self.assertIn("Growth", " ".join(self.ask("attention")["list"]))
        self.assertEqual(self.ask("changes")["list"], [])

        self.send("POST", "/api/merge")
        self.assertIn("Only Noa Friedman understands", " ".join(self.state()["noticed"]))
        self.assertEqual(self.ask("why", change="chat-api#2")["title"], "Not known")

        self.send("POST", "/api/slack")
        self.state()
        self.assertIn("woke customers", self.ask("why", change="chat-api#2")["quote"])

    def test_systems_people_and_teams(self):
        self.state()
        answer = self.ask("team", question="who is responsible on keycloack?")
        self.assertEqual(answer["title"], "Identity")
        self.assertIn("Maya Levin, who moved 5 services and can manage keycloak", answer["text"])
        self.assertIn("No one else here", answer["record"])
        self.assertIn("No record names a team", answer["sure"])
        self.assertEqual(self.ask("explain", question="who knows Keycloak?")["title"], "Maya Levin")
        self.assertEqual(self.ask("access", question="who can enter Keycloak?")["title"], "Maya Levin")
        self.assertEqual(self.ask("access", question="who can enter legacy auth?")["title"], "Not known")
        self.assertIn("no longer supported", self.ask("why", question="why keycloak?")["quote"])

        left = self.ask("state", question="who still uses legacy-auth?")
        self.assertEqual(left["title"], "5 of 8 services moved to keycloak")
        self.assertIn("billing-api, payments-api and reports-api", left["list"][1])
        self.assertEqual(self.ask("state", question="did billing move to keycloak?")["title"],
                         "billing-api uses legacy-auth")

        self.assertIn("Has left the company", self.ask("explain", question="Is Amir here?")["text"])
        self.assertEqual(self.ask("team", question="who is in the Reports team?")["list"],
                         ["Dana Cohen, Backend Developer", "Michal Arbel, Team Lead"])
        self.assertIn("Creates invoices", self.ask("about", "billing-api")["text"])

    def test_what_a_person_changed_lately(self):
        self.state()
        before = self.ask("changes", question="what is the latest changes of Tamar Golan?")
        self.assertIn("I found no work", before["text"])
        daniel = self.ask("other", question="who is Daniel?")
        self.assertEqual(daniel["list"], ['Asked for "Customers want to download their reports" (REP-12)'])
        why = self.ask("why", change="reports-api#1", question="why was the export built?")
        self.assertIn("Daniel Peretz asked for it", why["text"])
        story = json.loads(self.send("GET", "/api/story")[1])
        code = story["services"]["reports-api"]["export.py"] + "\n\ndef one_more():\n    return 1\n"
        with patch("lore.pipeline.code_version", return_value="newer code"):  # Lore was edited meanwhile
            self.send("POST", "/api/own-merge", {"by": "tamar", "service": "reports-api", "file": "export.py",
                                                 "text": code, "title": "Add one more"})
            self.state()
        self.assertIn('"Add one more', self.ask("changes")["text"])
        for question in ("what is the latest changes of Tamar Golan?", "what is the latest changes of Tomer Golan?",
                         "what did golan change?", "what did tamra goln change?", "What did Tamarr change?"):
            for kind in ("changes", "other"):
                answer = self.ask(kind, question=question)
                self.assertEqual(answer["title"], "Tamar Golan", question)
                self.assertIn('"Add one more', answer["list"][0])
        summary = self.ask("other", question="who is Tamar Golan?")
        self.assertEqual(summary["list"], ["Knows reports-api: fixed it", 'Asked for "Replace legacy-auth with Keycloak" (IDN-4)',
                                           "Talked in Slack about organizations-api"])
        self.assertNotIn("Add one more", json.dumps({**summary, "steps": []}))
        later = self.ask("changes", question="what did she change?", before=summary["about"])
        self.assertIn('"Add one more', later["list"][0])
        dana = self.ask("other", question="who is Dana?")["list"]
        self.assertEqual(dana, ["Knows reports-api: built it, fixed it and reviewed it in depth"])
        self.assertIn("Knows reports-api", self.ask("other", question="did Dana leave?")["list"][0])
        self.assertIn("I think you mean Tamar Golan", self.ask("other", question="and Tomer Golan?")["text"])
        self.assertEqual(self.ask("other", question="write a poem")["title"], "I cannot help with that")

    def test_someone_says_that_they_are_no_longer_responsible(self):
        self.state()
        before = json.loads(self.send("GET", "/api/map")[1])
        text = "im not respinsible any more in identity-api"
        with patch("lore.personal.read_message", return_value="stopped"):
            self.send("POST", "/api/own-message", {"by": "maya", "text": text})
            self.state()
        after = json.loads(self.send("GET", "/api/map")[1])
        self.assertEqual([found["text"] for found in after["found"]], [
            "No one else in the Identity team has worked on identity-api. Tamar Golan should choose who takes care of it.",
            "Maya Levin is no longer responsible for identity-api. The Identity team still is."])
        self.assertIn(text, after["found"][1]["proof"][0])
        self.assertEqual(before["services"], after["services"])  # the team stays
        self.assertEqual([link for link in before["links"] if link not in after["links"]],
                         [{"person": "maya", "service": "identity-api", "code": False}])
        self.assertIn("Ask Tamar Golan", self.ask("team", "identity-api")["text"])
        self.assertIn("no longer responsible", self.ask("explain", "identity-api")["text"])
        self.assertIn("no longer responsible for identity-api",
                      " ".join(self.ask("other", question="who is Maya?")["list"]))
        self.assertIn("identity-api needs a new person", " ".join(self.ask("attention")["list"]))

    def test_a_message_in_the_connected_slack_changes_the_team(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        connected = Path(folder.name)
        text = "Billing is responsible for reports-api now"
        (connected / "slack_people.json").write_text('{"me@home.example": "tamar"}')
        saved = {"channels": {"C1": "lore-testing"}, "people": {}, "threads": []}
        (connected / "slack_live.json").write_text(json.dumps(saved))

        def read(source, channels=None):  # what Slack returns once the message is there
            saved["people"] = {"U1": {"name": "Me", "email": "me@home.example"}}
            saved["threads"] = [{"channel_id": "C1", "channel": "lore-testing", "ts": "1798403000.0", "replies": 0,
                                 "last_reply": None, "messages": [{"user": "U1", "ts": "1798403000.0", "text": text}]}]
            (source / "slack_live.json").write_text(json.dumps(saved))
            (source / "slack.status").write_text('{"read_at": "now", "problem": null}')
        said = {"quote": text, "kind": "states", "service": "reports-api", "team": "Billing"}
        with patch("lore.slack.read_slack", side_effect=read), \
             patch("lore.statements.read_thread", side_effect=lambda model, thread, *_:
                   said if text in str(thread) else NOTHING_SAID):
            show = chat.Show(connected=connected)
            self.addCleanup(show.close)
            self.server.RequestHandlerClass = chat.make_handler(show, self.port)
            self.state()
            answer = self.ask("team", "reports-api")
        self.assertEqual(answer["title"], "Billing")
        self.assertIn(f"Tamar Golan said so in Slack: “{text}”", answer["text"])
        self.assertIn("Slack, #lore-testing", answer["proof"][0])

    def test_the_code_can_come_from_a_real_project_and_the_company_stays(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        code = Path(folder.name) / "acme__engine"
        repo = Repo(code / "lore" / "repos" / "fast-gpu")
        repo.commit("a.c", "int a;\n", "Add a (#1)")
        for name, data in {
            "lore/pull_requests": [{"service": "fast-gpu", "number": 1, "date": "2026-12-01", "author": "real-ann",
                                    "title": "Add a", "description": "", "ticket": None, "approved_by": [], "reviews": []}],
            "lore/tickets": [], "lore/hr": [{"id": "real-ann", "name": "real-ann", "email": "a@users.noreply.github.com",
                                                 "active": True, "team": "real-ann", "manager": None, "role": "contributor"}], "areas": {"fast-gpu": "fast-gpu"},
            "lore/services": [{"id": "fast-gpu", "does": "The files in fast-gpu/", "registered_owner": None}]}.items():
            (code / f"{name}.json").write_text(json.dumps(data))
        with patch("project.Projects.look", return_value=False):
            show = chat.Show(projects=chat.project.Projects(Path(folder.name)))
            self.addCleanup(show.close)
            self.server.RequestHandlerClass = chat.make_handler(show, self.port)
            wrong = json.loads(self.send("POST", "/api/code", {"project": "not/imported"})[1])
            self.assertIn("Read this project", wrong["error"])
            self.assertIsNone(json.loads(self.send("POST", "/api/code", {"project": "acme/engine"})[1])["error"])
            state = self.state()
            found = json.loads(self.send("GET", "/api/map")[1])
            self.assertEqual(state["code"], "acme/engine")
            self.assertEqual([service["id"] for service in found["services"]], ["fast-gpu"])
            self.assertEqual([person["name"] for person in found["people"]], ["real-ann"])
            self.assertEqual(len(json.loads(self.send("GET", "/api/story")[1])["people"]), 10)
            self.assertIn("comes from GitHub", show.own_merge())
            self.send("POST", "/api/code", {"project": None})
            self.assertIn("reports-api", json.loads(self.send("GET", "/api/story")[1])["services"])

    def test_the_next_question_continues(self):
        self.state()
        first = self.ask("team", "reports-api", question="Who should fix the export?")
        self.assertIn("Talk to Dana Cohen", first["text"])
        person = "who is the person to talk to?"
        self.assertEqual(self.ask("team", question=person, before=first["about"])["title"], "Dana Cohen")
        self.assertEqual(self.ask("explain", question=person)["title"], "I am not sure what you mean")
        team = self.ask("team", question="who own reports team?", before=first["about"])
        self.assertIn("Michal Arbel leads the team", team["text"])
        self.assertEqual(self.ask("team", question="who fixes kubernetes?", words="kubernetes",
                                  before=first["about"])["title"], "I found nothing about that")
        for wrong in ("text", {"service": "no-such"}, {"service": ["x"]}, {"person": 5}):
            self.assertEqual(self.ask("explain", question=person, before=wrong)["title"],
                             "I am not sure what you mean")

    def test_how_it_is_built(self):
        self.state()
        built = json.loads(self.send("GET", "/api/built")[1])
        self.assertEqual(set(built["sources"]), {"git", "pr", "ticket", "slack", "doc", "hr"})
        self.assertIn("Dana Cohen added a new file in reports-api", built["sources"]["git"]["says"])
        self.assertEqual(built["sources"]["pr"]["learns"], "Michal Arbel shaped its design, and can explain it.")
        self.assertIn("decides nothing", built["sources"]["slack"]["learns"])
        self.assertIn("The document is old", built["sources"]["doc"]["learns"])
        self.assertEqual([built["questions"][name]["answer"] for name in ("explain", "team", "true")],
                         ["Dana Cohen", "Reports", "Not yet"])
        self.assertIn("Growth", built["questions"]["team"]["more"])
        self.assertEqual(built["by_rules"] + built["by_model"], 20)
        self.assertLess(built["by_model"], built["by_rules"])
        self.send("POST", "/api/merge")
        self.state()
        later = json.loads(self.send("GET", "/api/built")[1])
        self.assertGreater(later["by_rules"] + later["by_model"], 20)
        steps = self.ask("team", question="who is responsible on keycloack?")["steps"]
        self.assertEqual([step["by"] for step in steps], ["code", "model", "code", "code"])
        self.assertIn("keycloak", steps[0]["did"])

    def map(self):
        return json.loads(self.send("GET", "/api/map")[1])

    def test_someone_leaves_and_comes_back(self):
        self.state()
        before = self.map()
        self.assertEqual(before["people"][0]["name"], "Maya Levin")
        self.assertNotIn("Amir Katz", [person["name"] for person in before["people"]])
        self.assertEqual({(link["service"], link["code"]) for link in before["links"] if link["person"] == "maya"},
                         {("identity-api", False), ("organizations-api", True), ("chat-api", False),
                          ("notifications-api", False), ("dashboard-api", False)})

        self.send("POST", "/api/leave", {"person": "maya"})
        self.assertEqual(self.state()["gone"], "maya")
        after = self.map()
        found = {item["text"]: " ".join(item["proof"]) for item in after["found"]}
        self.assertEqual(set(found), {
            "Maya Levin left, but still has access: keycloak_admin.",
            "Nobody here understands startup.py in organizations-api now.",
            "organizations-api has no responsible team now.",
            "identity-api has no responsible team now."})
        self.assertIn("organizations-api#2", found["Nobody here understands startup.py in organizations-api now."])
        self.assertIn("nobody who works here is in the Identity team", found["identity-api has no responsible team now."])
        self.assertIn("Tamar Golan", found["identity-api has no responsible team now."])
        self.assertEqual(before["links"], after["links"])
        self.assertEqual({s["id"] for s in after["services"] if not s["team"]}, {"identity-api", "organizations-api"})
        self.assertEqual(self.ask("explain", question="who knows Keycloak?")["title"], "Not known")

        self.send("POST", "/api/leave", {"person": None})
        self.assertIsNone(self.state()["gone"])
        self.assertEqual(self.map(), before)

        self.send("POST", "/api/leave", {"person": "dana"})
        self.state()
        calm = self.map()
        self.assertEqual(calm["found"], [])
        self.assertIn("Michal Arbel and Omer Dayan still understand reports-api.", calm["still"])

    def test_a_merge_changes_the_map(self):
        self.state()
        self.assertNotIn("Noa Friedman", [person["name"] for person in self.map()["people"]])
        self.send("POST", "/api/merge")
        self.state()
        after = self.map()
        self.assertIn({"person": "noa", "service": "chat-api", "code": True}, after["links"])
        self.assertEqual(after["code"]["file"], "quiet_hours.py")
        self.assertIn("+def is_quiet(hour):", after["code"]["lines"])
        self.assertIn("Only Noa Friedman understands quiet_hours.py", after["found"][0]["text"])

        self.send("POST", "/api/billing")
        self.state()
        after = self.map()
        self.assertEqual(after["code"]["lines"], ["-auth: legacy-auth", "+auth: keycloak"])
        self.assertIn("billing-api has moved", " ".join(item["text"] for item in after["found"]))

        self.send("POST", "/api/leave", {"person": "noa"})
        self.state()
        after = self.map()
        self.assertIn("Nobody here understands quiet_hours.py", " ".join(item["text"] for item in after["found"]))
        self.assertEqual(after["still"], [])
        self.assertIn("Maybe Identity, but a manager should decide.", " ".join(item["text"] for item in after["found"]))
        self.assertEqual({s["id"] for s in after["services"] if not s["sure"]}, {"chat-api", "notifications-api"})

    def test_a_person_writes_their_own_event(self):
        self.state()
        story = json.loads(self.send("GET", "/api/story")[1])
        self.assertNotIn("Amir Katz", [person["name"] for person in story["people"]])
        self.assertIn("def start", story["services"]["organizations-api"]["startup.py"])

        def merge(**changes):
            data = {"by": "yael", "service": "payments-api", "file": "refunds.py", "text": "def refund():\n    return 1",
                    "title": "Add refunds\nto payments", "why": ""}
            status, answer = self.send("POST", "/api/own-merge", {**data, **changes})
            self.assertEqual(status, 200)
            return json.loads(answer)["error"]
        for wrong in ({"by": "amir"}, {"service": "../x"}, {"file": "../x.py"}, {"file": ".git/config"}, {"title": " "},
                      {"text": ""}, {"text": "x" * 6000}, {"file": ["x"]}, {"file": "config.yaml", "text": "auth: legacy-auth"}):
            self.assertTrue(merge(**wrong), wrong)
        self.assertIsNone(self.state()["last"])

        self.assertIsNone(merge())
        self.assertEqual(self.state()["own"]["what"], "Yael Baron merges a change to payments-api")
        after = self.map()
        self.assertEqual(after["code"]["lines"], ["+def refund():", "+    return 1"])
        self.assertEqual((after["learned"]["text"], after["learned"]["by"]), ("Yael Baron built it.", "code"))
        self.assertIn("Only Yael Baron understands refunds.py in payments-api", after["found"][0]["text"])
        self.assertTrue(merge())  # nothing is different now

        self.assertTrue(json.loads(self.send("POST", "/api/own-message", {"by": "yael", "text": " "})[1])["error"])
        self.assertIsNone(json.loads(self.send("POST", "/api/own-message", {"by": "yael", "text": "Lunch?"})[1])["error"])
        self.assertEqual(self.state()["own"]["message"], "Lunch?")
        self.assertEqual(self.map()["found"], [])

    def test_only_people_on_the_map_can_leave(self):
        self.state()
        for person in ("amir", "no-such", ["maya"]):
            self.send("POST", "/api/leave", {"person": person})
            self.assertIsNone(self.state()["gone"])

    def test_what_the_model_invents_is_not_used(self):
        self.state()
        self.assertEqual(self.ask("team", "no-such-api")["title"], "I am not sure what you mean")
        self.assertEqual(self.ask("why", change="chat-api#99")["title"], "I know of no such change")
        self.assertEqual(self.ask("delete everything")["title"], "I cannot help with that")

    def test_other_sites_are_refused(self):
        for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}):
            self.assertEqual(self.send("GET", "/api/state", **headers)[0], 403)
            self.assertEqual(self.send("POST", "/api/merge", **headers)[0], 403)
        self.assertEqual(self.send("POST", "/api/merge", **{"Content-Type": "text/plain"})[0], 403)


if __name__ == "__main__":
    unittest.main()
