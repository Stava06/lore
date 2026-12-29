import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from lore.server import create_server

ROOT = Path(__file__).parent.parent


NOTHING_SAID = {"quote": "", "kind": "none", "service": "none", "team": "none"}


def fake_model(model, part, case):
    """Fixed answers, so these tests check the server and not the model."""
    if part == "reviewer":
        return ("designed" if case["title"] == "Add report export" else "reviewed"), "test"
    return ("extended" if "currency" in case["title"] else "fixed"), "test"


def no_reason(model, system, case, schema):
    return {"number": 0}


class ServerTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["uv", "run", "python", "company/build.py"], cwd=ROOT,
                       check=True, capture_output=True)
        # A copy, so real answers saved in build/lore.db are neither used nor changed.
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.source = Path(folder.name) / "build"
        shutil.copytree(ROOT / "build", cls.source, ignore=shutil.ignore_patterns("lore.*", "slack_*", "slack.status"))

    async def ask(self, tool, **arguments):
        with patch("lore.understand.understand", side_effect=fake_model), \
             patch("lore.statements.read_thread", return_value=NOTHING_SAID), \
             patch("lore.gaps.ask", side_effect=no_reason):
            async with Client(create_server(self.source)) as client:
                result = await client.call_tool(tool, arguments)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_all_tools_are_read_only(self):
        async with Client(create_server(self.source)) as client:
            tools = (await client.list_tools()).tools
        self.assertEqual(len(tools), 9)
        self.assertTrue(all(tool.annotations.read_only_hint for tool in tools))

    async def test_who_knows_keycloak(self):
        answer = await self.ask("who_knows", about="keycloak")
        self.assertEqual([p["name"] for p in answer["can_explain"]], ["Maya Levin"])
        self.assertEqual(answer["has_access"], {"keycloak_admin": ["Maya Levin"]})
        self.assertTrue(answer["only_one_person_knows"])

    async def test_the_person_who_removed_the_flag_is_not_suggested(self):
        answer = await self.ask("who_knows", about="report export")
        self.assertEqual([p["name"] for p in answer["can_explain"]][:2],
                         ["Dana Cohen", "Michal Arbel"])
        self.assertEqual([p["name"] for p in answer["no_longer_here"]], ["Amir Katz"])

    async def test_who_to_ask_about_a_file(self):
        answer = await self.ask("who_to_ask", files=["reports-api/export.py"])
        self.assertEqual([p["name"] for p in answer["ask"]], ["Dana Cohen", "Omer Dayan", "Michal Arbel"])
        self.assertTrue(all(change["source"].startswith("reports-api#")
                            for person in answer["ask"] for change in person["because"]))
        self.assertEqual([found["team"] for found in answer["responsible_teams"]], ["Reports"])
        nothing = await self.ask("who_to_ask", files=["nothing.py"])
        self.assertFalse(nothing["found"])

    async def test_who_is_finds_a_person_by_name(self):
        for name in ("Michal Arbel", "michal", "ARBEL"):
            answer = await self.ask("who_is", name=name)
            person, = answer["people"]
            self.assertEqual((person["name"], person["role"], person["team"], person["still_works_here"]),
                             ("Michal Arbel", "Team Lead", "Reports", True))
            self.assertEqual([(item["service"], item["did"], item["changes"]) for item in person["understands"]],
                             [("reports-api", ["designed", "reviewed"], 2)])
            self.assertNotIn("latest_changes", person)
        person, = (await self.ask("who_is", name="Michal", with_changes=True))["people"]
        self.assertEqual([(item["source"], item["what"]) for item in person["latest_changes"]],
                         [("reports-api#3", "reviewed"), ("reports-api#1", "designed")])

    async def test_who_is_shows_who_left_and_what_only_one_person_knows(self):
        amir, = (await self.ask("who_is", name="Amir"))["people"]
        self.assertFalse(amir["still_works_here"])
        maya, = (await self.ask("who_is", name="Maya Levin"))["people"]
        self.assertEqual(maya["files_only_they_understand"], ["organizations-api/startup.py"])
        self.assertEqual(maya["has_access"], ["keycloak_admin"])

    async def test_asking_and_talking_are_not_understanding(self):
        daniel, = (await self.ask("who_is", name="Daniel"))["people"]
        self.assertEqual(daniel["understands"], [])
        self.assertEqual([(ask["ticket"], ask["changed_services"]) for ask in daniel["asked_for"]],
                         [("REP-12", ["reports-api"])])
        tamar, = (await self.ask("who_is", name="Tamar"))["people"]
        self.assertEqual([talk["services"] for talk in tamar["talked_in_slack_about"]], [["organizations-api"]])
        self.assertEqual(tamar["understands"], [])
        experts = (await self.ask("who_knows", about="report export"))["can_explain"]
        self.assertNotIn("Daniel Peretz", [person["name"] for person in experts])
        event = (await self.ask("what_happened", about="report export"))["events"][0]
        self.assertEqual(event["asked_for_by"], {"name": "Daniel Peretz", "still_works_here": True})

    async def test_who_is_finds_a_team(self):
        answer = await self.ask("who_is", name="Reports team")
        self.assertEqual(answer["people"], [])
        team, = answer["teams"]
        self.assertIn("Michal Arbel", [person["name"] for person in team["members"]])
        self.assertIn("reports-api", [item["service"] for item in team["responsible_for"]])

    async def test_who_is_does_not_guess(self):
        self.assertFalse((await self.ask("who_is", name="Kim Novak"))["found"])
        other = await self.ask("who_is", name="Michal Engel")
        self.assertIn("may be someone else", " ".join(other["not_known"]))
        typo = await self.ask("who_is", name="Micahl")
        self.assertEqual([person["name"] for person in typo["people"]], ["Michal Arbel"])
        self.assertIn("closest one", " ".join(typo["not_known"]))

    async def test_an_answer_without_git_says_that_it_may_be_old(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "build"
            shutil.copytree(self.source, source, ignore=shutil.ignore_patterns("lore.*"))
            with patch.object(self, "source", source):
                fresh = await self.ask("who_is", name="Michal")
                shutil.rmtree(source / "repos")
                old = await self.ask("who_is", name="Michal")
                (source / "lore.db").unlink()
                nothing = await self.ask("who_is", name="Michal")
        self.assertNotIn("may_be_out_of_date", fresh)
        self.assertEqual(old["people"], fresh["people"])
        self.assertIn("may_be_out_of_date", old)
        self.assertEqual(old["true_as_of"], fresh["last_change_in_the_sources_seen_at"])
        self.assertFalse(nothing["found"])

    async def test_responsible_team(self):
        for about, team in (("organizations-api", "Identity"), ("report export", "Reports")):
            service = (await self.ask("responsible_team", about=about))["services"][0]
            self.assertEqual(service["team"], team)
            self.assertIn("decided by Lore", service["how_we_know"])

    async def test_a_missing_reason_is_shown_as_missing_with_where_lore_searched(self):
        answer = await self.ask("what_happened", about="new-export flag")
        events = answer["events"]
        last = events[-1]
        self.assertEqual((last["source"], last["description"], last["ticket"]),
                         ("reports-api#2", None, None))
        self.assertEqual(answer["slack_conversations_that_may_explain"], [])
        self.assertIn(last["reason"]["known"], (None, False))
        self.assertIn("review comments", answer["searched_in"])
        self.assertIn('-    if flag_enabled("new-export"):', events[-1]["code_change"])

    async def test_current_state_and_outdated_document(self):
        migration = (await self.ask("current_state"))["migrations"][0]
        self.assertEqual([s["service"] for s in migration["not_moved"]],
                         ["billing-api", "payments-api", "reports-api"])
        self.assertEqual([d["title"] for d in migration["outdated_documents"]],
                         ["Creating a new organization"])

    async def test_company_overview(self):
        answer = await self.ask("company_overview")
        self.assertEqual({s["service"]: s["responsible_today"]
                          for s in answer["services_without_a_valid_team_on_record"]},
                         {"organizations-api": "Identity", "reports-api": "Reports"})
        self.assertEqual(answer["files_only_one_person_here_understands"],
                         {"Maya Levin": ["organizations-api/startup.py"]})
        self.assertEqual([d["title"] for d in answer["documents_that_are_out_of_date"]],
                         ["Creating a new organization"])

    async def test_an_unknown_subject_is_not_guessed(self):
        self.assertFalse((await self.ask("who_knows", about="kubernetes"))["found"])


if __name__ == "__main__":
    unittest.main()
