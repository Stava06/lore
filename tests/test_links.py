"""A link between services needs a line of code that proves it."""

import sqlite3
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from lore.answers import connected_services
from lore.changes import differences
from lore.database import create
from lore.links import all_links, find_links, links_in_compose, needed_in, reached
from tests.helpers import Repo

sys.path.insert(0, str(Path(__file__).parent.parent / "company"))

import questions  # noqa: E402

SERVICES = {"shop-api", "login-api", "mail-api", "docs", "src", "src-models"}
PLACES = defaultdict(set, {"tools.py": {("mail-api", "tools.py")}, "same.py": {("mail-api", "same.py"), ("docs", "same.py")},
                           "string.h": {("docs", "string.h")}, "models.h": {("src-models", "models.h"), ("docs", "models/models.h")}})


class LineTest(unittest.TestCase):
    def needs(self, text, file="app.py", service="shop-api"):
        return (needed_in(service, file, text, SERVICES, PLACES) or (None, None))[1]

    def test_an_address_of_another_service(self):
        for text in ('LOGIN = "http://login-api"', "url: https://login-api:8080/users", 'get(f"http://login-api/{who}")',
                     "grpc://login-api.internal:50051", 'channel = grpc.insecure_channel("login-api:50051")',
                     "LOGIN_HOST=login-api", "  host: login-api"):
            self.assertEqual(self.needs(text), "login-api", text)

    def test_what_only_looks_like_a_link(self):
        for text in ('"https://login-api.com/help"', '"https://docs.example.com"', "# see http://login-api", '"http://shop-api/me"',
                     '"http://login-api-old/users"', '"login-api is great"', "config://docs", '"docs: how to start"', '"login-api:latest"', "title = docs", "HOST = login-api.com"):
            self.assertIsNone(self.needs(text), text)

    def test_an_import_must_lead_to_one_service(self):
        self.assertEqual(self.needs("from tools import send"), "mail-api")
        self.assertIsNone(self.needs("import same"))  # two services have it
        self.assertIsNone(self.needs("import json"))
        PLACES["money.proto"] = {("docs", "money.proto")}  # money_pb2 is made from it when the code is built
        self.assertEqual(self.needs("import money_pb2_grpc"), "docs")
        self.assertIsNone(self.needs('#include "string.h"', "a.c"))
        # The path next to the file wins over a similar path somewhere else.
        self.assertEqual(self.needs('#include "models/models.h"', "a.cpp", "src"), "src-models")


class CompanyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        repos = Path(folder.name) / "repos"
        self.db = create(Path(folder.name) / "lore.db")
        self.addCleanup(self.db.close)
        for name, code in (("page-api", 'A = "http://shop-api"\n'), ("shop-api", 'B = "http://login-api"\nC = "http://login-api/x"\n'),
                           ("login-api", "x = 1\n")):
            self.db.execute("INSERT INTO services VALUES (?, '', NULL)", (name,))
            Repo(repos / name).commit("clients.py", code)
        find_links(self.db, repos)

    def test_each_link_has_its_proof(self):
        self.assertEqual(all_links(self.db)[1], {
            "service": "shop-api", "needs": "login-api", "kind": "call", "event": "", "line": "shop-api/clients.py:1",
            "text": 'B = "http://login-api"', "times": 2})

    def test_what_may_stop_also_through_others(self):
        found = connected_services(self.db, "login-api")
        self.assertEqual([item["service"] for item in found["needed_by"]], ["shop-api"])
        self.assertEqual([(item["service"], item["through"]) for item in found["may_also_be_affected"]], [("page-api", ["shop-api"])])
        self.assertFalse(connected_services(self.db, "other-api")["found"])

    def test_a_circle_ends(self):
        self.assertEqual(reached([{"service": "a", "needs": "b"}, {"service": "b", "needs": "a"}], "a"), {"b": ["a", "b"]})


class EventTest(unittest.TestCase):
    def links(self, **code):
        """code: {service: the text of its file}. Return {(who listens, to whom, event)}"""
        with tempfile.TemporaryDirectory() as folder:
            db = create(":memory:")
            for name, text in code.items():
                db.execute("INSERT INTO services VALUES (?, '', NULL)", (name,))
                Repo(Path(folder) / name).commit("app.txt", text)
            find_links(db, Path(folder))
            found = {(link["service"], link["needs"], link["event"]) for link in all_links(db) if link["kind"] == "event"}
            db.close()
            return found

    def test_libraries_of_different_languages(self):
        for tells, hears in (
                ('channel.basic_publish(exchange="", routing_key="order.paid", body=b)', 'channel.queue_bind("mail", "shop", "order.paid")'),
                ('producer.send("order.paid", order)', 'consumer = KafkaConsumer("order.paid")'),
                ('template.send("order.paid", order);', '@KafkaListener(topics = "order.paid")'),
                ("await producer.send({\n  topic: 'order.paid',\n});", "await consumer.subscribe({\n  topics: ['order.paid'],\n})")):
            self.assertEqual(self.links(shop=tells, mail=hears), {("mail", "shop", "order.paid")}, tells)

    def test_an_event_that_is_saved_first_and_sent_later(self):
        self.assertEqual(self.links(shop='save(order, event=("order.paid", order))', mail='listen({"order.paid": thank})'),
                         {("mail", "shop", "order.paid")})
        # Two services name it and none sends it, so nobody knows who does.
        self.assertEqual(self.links(shop='X = "order.paid"', bank='X = "order.paid"', mail='listen({"order.paid": thank})'), set())

    def test_what_is_not_an_event(self):
        self.assertEqual(self.links(shop='send("order"); send("utf-8"); send("page.html")',
                                    mail='listen("order"); listen("utf-8"); listen("page.html")'), set())
        self.assertEqual(self.links(shop='# publish("order.paid")', mail='listen("order.paid")'), set())


class ComposeTest(unittest.TestCase):
    def test_settings_outside_the_folder_of_the_service(self):
        found = links_in_compose("""
services:
  shop:
    environment:
      LOGIN: login:50051
      BANK_URL: https://bank.example.com
    depends_on: {mail: {condition: service_healthy}, queue: {condition: service_healthy}}
  mail:
    environment: ["LOGIN_HOST=login"]
  queue: {image: rabbitmq}
""", {"shop", "login", "mail"})
        self.assertEqual([link[:4] for link in found],
                         [("shop", "login", "call", 5), ("shop", "mail", "start", 3), ("mail", "login", "call", 9)])

    def test_a_file_that_cannot_be_read(self):
        for text in ("", "services: [", "services: none", "a: 1", "services:\n  shop: null"):
            self.assertEqual(list(links_in_compose(text, {"shop"})), [])


class NewsTest(unittest.TestCase):
    def test_a_new_link_is_news(self):
        def seen(**more):
            return {"teams": {}, "migrations": {}, "personal": {}, "without_a_person": {}, "alone": {}, "nobody": [],
                    "access": [], "reasons": {}, "documents": {}, **more}
        now = seen(links=["a|b"])
        self.assertEqual(differences(seen(links=[]), now), ["a: needs b"])
        self.assertEqual(differences(now, seen(links=[])), ["a: no longer needs b"])
        self.assertEqual(differences(seen(), now), [])  # Lore learned to see links, and nothing happened

    def test_a_person_is_not_a_link(self):
        db = sqlite3.connect(":memory:")
        for question, kind in (("what breaks if shop-api is down", "links"), ("shop-api is down, who should I talk to", "team")):
            asked = {"kind": "team", "service": "shop-api", "change": None, "named": True, "system": None, "person": None, "team": None}
            questions.correct(db, question, asked)
            self.assertEqual(asked["kind"], kind)


if __name__ == "__main__":
    unittest.main()
