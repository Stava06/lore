"""Reading Slack, with a small invented Slack instead of the real one."""

import io
import json
import os
import stat
import tempfile
import time
import unittest
from contextlib import closing
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs

from lore import pipeline, slack
from lore.database import create
from lore.personal import read_personal
from lore.statements import read_statements

NOW = time.time()
LONG_AGO, TODAY = f"{NOW - 40 * 86400:.6f}", f"{NOW - 60:.6f}"


class FakeSlack:
    def __init__(self):
        self.asked, self.error, self.slow = [], None, 0
        self.channels = [{"id": "C1", "name": "engineering", "is_member": True},
                         {"id": "C2", "name": "random", "is_member": False}]
        self.history = [
            {"ts": TODAY, "user": "U2", "text": "Lunch?"},
            {"ts": f"{NOW - 90:.6f}", "user": "U1", "subtype": "channel_join", "text": "<@U1> has joined"},
            {"ts": f"{NOW - 95:.6f}", "user": "U9", "bot_id": "B1", "text": "Build passed"},
            {"ts": LONG_AGO, "thread_ts": LONG_AGO, "user": "U2", "reply_count": 1, "latest_reply": TODAY,
             "text": "<@U1> who owns billing-api? See <https://x.example|the page> &amp; <#C1|engineering>"}]
        self.replies = [self.history[-1],
                        {"ts": TODAY, "thread_ts": LONG_AGO, "user": "U1", "text": "Identity owns billing-api now"}]
        self.users = [{"id": "U1", "real_name": "Tamar", "profile": {"email": "Tamar@acme.example"}},
                      {"id": "U2", "real_name": "maya", "profile": {}},
                      {"id": "U3", "real_name": "Never wrote", "profile": {"email": "n@acme.example"}}]

    def __call__(self, request, timeout):
        method = request.full_url.rsplit("/", 1)[1]
        asked = {key: value[0] for key, value in parse_qs(request.data.decode()).items()}
        self.asked.append(method)
        assert request.get_header("Authorization") == "Bearer xoxb-test"
        if self.slow:
            self.slow -= 1
            headers = Message()
            headers["Retry-After"] = "7"
            raise HTTPError(request.full_url, 429, "slow down", headers, None)
        if self.error:
            return io.BytesIO(json.dumps({"ok": False, "error": self.error}).encode())
        if method == "conversations.history":  # two pages
            half = 2 if "cursor" in asked else 0
            found = {"messages": self.history[half:half + 2] if half == 0 else self.history[half:],
                     "response_metadata": {"next_cursor": "" if half else "more"}}
        else:
            found = {"conversations.list": {"channels": self.channels},
                     "conversations.replies": {"messages": self.replies},
                     "users.list": {"members": self.users}}[method]
        return io.BytesIO(json.dumps({"ok": True, **found}).encode())


class SlackTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.fake = Path(folder.name), FakeSlack()
        self.people = [{"id": "tamar", "email": "tamar@acme.example", "active": True},
                       {"id": "maya", "email": "maya@acme.example", "active": True}]
        self.write("hr.json", self.people)
        self.write("slack.json", [{"date": "2026-01-01", "channel": "old", "messages": [{"by": "maya", "text": "Hi"}]}])
        for patcher in (patch("lore.slack.urlopen", self.fake), patch("lore.slack.time.sleep"),
                        patch("lore.slack.TOKEN", self.source / "home" / "token"),
                        patch.dict(os.environ, {"LORE_SLACK_TOKEN": "xoxb-test"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, data):
        (self.source / name).write_text(json.dumps(data), encoding="utf-8")

    def connect(self):
        return slack.read_slack(self.source, slack.find_channels("xoxb-test", ["#engineering"]))

    def test_only_named_public_channels_that_invited_lore(self):
        self.assertEqual(slack.find_channels("xoxb-test", ["#Engineering"]), {"C1": "engineering"})
        for name in ("random", "secret"):
            with self.assertRaises(slack.SlackProblem):
                slack.find_channels("xoxb-test", [name])

    def test_messages_become_conversations(self):
        self.assertEqual(self.connect(), 2)
        old, first, second = slack.read_threads(self.source)
        self.assertEqual(old["channel"], "old")
        self.assertEqual(first["date"], slack.day(LONG_AGO))
        self.assertEqual([m["text"] for m in first["messages"]],
                         ["@Tamar who owns billing-api? See the page (https://x.example) & #engineering",
                          "Identity owns billing-api now"])
        self.assertEqual(first["messages"][1]["date"], slack.day(TODAY))
        self.assertEqual([m["text"] for m in second["messages"]], ["Lunch?"])

    def test_people_are_known_by_email_and_never_by_name(self):
        self.connect()
        first = slack.read_threads(self.source)[1]
        self.assertEqual([m["by"] for m in first["messages"]], ["maya (not in the HR list)", "tamar"])
        self.assertNotIn("Never wrote", slack.copy_of(self.source).read_text())

    def test_an_account_can_be_linked_to_a_person(self):
        self.fake.users[1]["profile"]["email"] = "me@home.example"
        self.connect()
        with self.assertRaises(slack.SlackProblem):
            slack.link(self.source, "me@home.example", "nobody")
        slack.link(self.source, "Me@home.example", "maya")
        self.assertEqual([m["by"] for m in slack.read_threads(self.source)[1]["messages"]], ["maya", "tamar"])
        slack.link(self.source, "me@home.example", "tamar")
        self.assertEqual(slack.read_threads(self.source)[1]["messages"][0]["by"], "tamar")

    def test_without_the_file_only_the_connection_is_read(self):
        (self.source / "slack.json").unlink()
        with self.assertRaises(FileNotFoundError):
            slack.read_threads(self.source)
        self.connect()
        self.assertEqual(len(slack.read_threads(self.source)), 2)

    def test_reading_again_asks_only_for_new_replies_and_changes_nothing(self):
        self.connect()
        before = slack.copy_of(self.source).stat().st_mtime_ns
        self.fake.asked.clear()
        slack.read_slack(self.source)
        self.assertNotIn("conversations.replies", self.fake.asked)
        self.assertEqual(slack.copy_of(self.source).stat().st_mtime_ns, before)
        self.fake.history[-1].update(reply_count=2, latest_reply=f"{NOW:.6f}")
        self.fake.replies.append({"ts": f"{NOW:.6f}", "user": "U2", "text": "Thanks"})
        slack.read_slack(self.source)
        self.assertEqual(len(slack.read_threads(self.source)[1]["messages"]), 3)

    def test_a_deleted_message_leaves_the_copy(self):
        self.connect()
        del self.fake.history[0]
        self.assertEqual(slack.read_slack(self.source), 1)
        self.assertNotIn("Lunch", slack.copy_of(self.source).read_text())

    def test_a_problem_keeps_the_copy_and_is_remembered(self):
        self.connect()
        self.fake.error = "token_revoked"
        with self.assertRaises(slack.SlackProblem):
            slack.read_slack(self.source)
        self.assertEqual(len(slack.read_threads(self.source)), 3)
        self.assertIn("cancelled", slack.status(self.source)["problem"])
        self.assertIsNotNone(slack.status(self.source)["read_at"])
        self.fake.error = None
        slack.read_slack(self.source)
        self.assertIsNone(slack.status(self.source)["problem"])

    def test_waits_when_slack_says_so(self):
        self.fake.slow = 1
        with patch("lore.slack.time.sleep") as sleep:
            slack.find_channels("xoxb-test", ["engineering"])
        sleep.assert_called_once_with(7)

    def test_the_background_reads_only_when_it_is_time(self):
        slack.read_when_due(self.source)
        self.assertEqual(self.fake.asked, [])  # not connected
        self.connect()
        self.fake.asked.clear()
        slack.read_when_due(self.source)
        self.assertEqual(self.fake.asked, [])
        slack.read_when_due(self.source, every=0)
        self.assertIn("conversations.history", self.fake.asked)

    def test_a_slack_problem_does_not_stop_the_watching(self):
        heard, turns = [], iter([True, False])
        with patch("lore.pipeline.read_when_due", side_effect=slack.SlackProblem("no")), \
             patch("lore.pipeline.prepare", side_effect=ValueError("reached")), \
             patch("lore.pipeline.time.sleep"):
            pipeline.watch(self.source, lambda _, text: heard.append(text), keep_going=lambda: next(turns))
        self.assertIn("Slack was not read", heard[0])
        self.assertIn("reached", heard[1])

    def test_the_token_is_readable_only_by_its_owner_and_can_be_deleted(self):
        with patch.dict(os.environ):
            del os.environ["LORE_SLACK_TOKEN"]
            self.assertIsNone(slack.saved_token())
            slack.save_token("xoxb-test")
            self.assertEqual(stat.S_IMODE(slack.TOKEN.stat().st_mode), 0o600)
            self.connect()
            slack.disconnect(self.source)
            self.assertIsNone(slack.saved_token())
        self.assertIsNone(slack.status(self.source))
        self.assertEqual(len(slack.read_threads(self.source)), 1)

    def test_what_was_said_counts_from_its_own_day(self):
        self.fake.replies[1]["text"] = "Identity owns billing-api now. I own billing-api."
        self.connect()
        with closing(create(self.source / "lore.db")) as db:
            db.executemany("INSERT INTO people VALUES (?, ?, ?, 'Manager', 1, 'Identity', NULL)",
                           [(p["id"], p["id"], p["email"]) for p in self.people])
            db.execute("INSERT INTO services VALUES ('billing-api', 'Sends invoices', 'Old')")
            answer = {"quote": "Identity owns billing-api now", "kind": "states",
                      "service": "billing-api", "team": "Identity"}
            with patch("lore.statements.read_thread", return_value=answer), \
                 patch("lore.personal.read_message", return_value="started"):
                self.assertTrue(read_statements(db, self.source) and read_personal(db, self.source))
            today = slack.day(TODAY)
            self.assertEqual(db.execute("SELECT person_id, date, counts FROM statements").fetchall(),
                             [("tamar", today, 1)])
            self.assertEqual(db.execute("SELECT person_id, date FROM personal").fetchall(), [("tamar", today)])


if __name__ == "__main__":
    unittest.main()
