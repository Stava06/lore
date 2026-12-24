"""The screen shows what Lore finds, and only this computer's own page may use it."""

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

import screen  # noqa: E402


def fake_gap(model, system, case, schema):
    if system == gaps.PICK:
        return {"number": next((int(number) for number, text in case["sentences"].items()
                                if "woke customers" in text), 0)}
    if system == gaps.JUDGE:
        return {"because": "", "verdict": "reason"}
    return {"change": "Add quiet hours"}


class ScreenTest(unittest.TestCase):
    def setUp(self):
        for target, options in (("lore.understand.understand", {"side_effect": fake_model}),
                                ("lore.statements.read_thread", {"return_value": NOTHING_SAID}),
                                ("lore.gaps.ask", {"side_effect": fake_gap}),
                                ("builtins.print", {})):
            patcher = patch(target, **options)
            patcher.start()
            self.addCleanup(patcher.stop)
        show = screen.Show()
        self.addCleanup(show.close)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = self.server.server_port
        self.server.RequestHandlerClass = screen.make_handler(show, self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, data=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(data or {}),
                           {"Content-Type": "application/json", **headers})
        reply = connection.getresponse()
        return reply.status, reply.read()

    def state(self):
        """Wait until Lore has read the last change by itself."""
        for _ in range(150):
            state = json.loads(self.ask("GET", "/api/state")[1])
            if state["up_to_date"]:
                return state
            time.sleep(0.2)
        self.fail("Lore did not update")

    def reason(self):
        changes = json.loads(self.ask("GET", "/api/service/chat-api")[1])["changes"]
        return next(c["reason"] for c in changes if c["title"] == "Add quiet hours")

    def test_the_whole_story(self):
        services = {s["id"]: s for s in self.state()["services"]}
        self.assertEqual((services["reports-api"]["record"], services["reports-api"]["team"],
                          services["reports-api"]["record_is_a_team"]), ("Growth", "Reports", False))

        self.ask("POST", "/api/setup")
        for question in self.state()["questions"]:
            self.assertEqual(self.ask("POST", "/api/answer", {"id": question["id"], "text": "yes"})[0], 200)
        state = self.state()
        self.assertEqual(state["questions"], [])
        self.assertEqual({s["status"] for s in state["services"]}, {"registered", "confirmed"})
        self.assertEqual(self.ask("POST", "/api/answer", {"id": 1, "text": "yes"})[0], 409)

        self.ask("POST", "/api/merge")
        state = self.state()
        self.assertIn("billing-api: moved (Replace legacy-auth with Keycloak)",
                      [item["change"] for item in state["noticed"]])
        self.assertFalse(self.reason()["known"])

        self.ask("POST", "/api/slack")
        self.state()
        self.assertIn("woke customers", self.reason()["quote"])

    def test_other_sites_are_refused(self):
        for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}):
            self.assertEqual(self.ask("GET", "/api/state", **headers)[0], 403)
            self.assertEqual(self.ask("POST", "/api/merge", **headers)[0], 403)
        self.assertEqual(self.ask("POST", "/api/merge", **{"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.ask("GET", "/api/service/no-such")[0], 404)


if __name__ == "__main__":
    unittest.main()
