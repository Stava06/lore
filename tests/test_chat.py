"""The chat answers only from what Lore knows, and only this computer's own page may use it."""

import http.client
import json
import sys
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

    def ask(self, kind, service="none", change="none", words="", question="a question"):
        self.route = {"kind": kind, "service": service, "change": change, "words": words}
        return json.loads(self.send("POST", "/api/ask", {"question": question})[1])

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
