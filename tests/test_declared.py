"""A project says itself which of its folders are services."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "sources"))

import github  # noqa: E402
from declared import declared_services  # noqa: E402


def declared(files):
    """files: {name: text}"""
    return declared_services(list(files), files.get)


class DeclaredTest(unittest.TestCase):
    def test_a_folder_for_each_service(self):
        self.assertEqual(declared({
            "compose.yaml": "services:\n  orders: {build: ./src/orders-api}\n  web: {build: {context: src/web}}\n  db: {image: postgres}\n",
            "src/orders-api/app/main.py": "", "src/web/page.js": ""}), {"src/orders-api": "orders", "src/web": "web"})

    def test_one_dockerfile_for_all(self):
        files = {"Dockerfile": "", "services/orders/app/main.py": "", "services/mail/app/main.py": "", "docs/orders.md": ""}
        self.assertEqual(declared({**files, "docker-compose.yml": """
services:
  orders: {build: {context: ., args: {SERVICE: orders}}}
  mailer: {build: {context: ., args: [SERVICE=mail]}}
"""}), {"services/orders": "orders", "services/mail": "mailer"})

    def test_a_dockerfile_in_a_folder_of_the_root(self):
        self.assertEqual(declared({
            "compose.yml": "services:\n  cart: {build: {context: ., dockerfile: src/cart/Dockerfile}}\n",
            "src/cart/Dockerfile": "", "src/cart/main.go": ""}), {"src/cart": "cart"})

    def test_only_dockerfiles(self):
        self.assertEqual(declared({"cart/Dockerfile": "", "cart/main.go": "", "docker/Dockerfile": "", "docker/run.sh": "",
                                   "empty/Dockerfile": "", "libs/events/events.py": ""}), {"cart": "cart", "libs/events": "events"})

    def test_a_project_that_says_nothing(self):
        for files in ({"src/a.c": "", "lib/b/b.c": "", "Dockerfile": ""}, {"compose.yaml": "services: ["}, {"compose.yaml": "- a"}):
            self.assertEqual(declared(files), {})

    def test_a_folder_that_is_not_clear(self):
        self.assertEqual(declared({"compose.yaml": "services:\n  cart: {build: .}\n", "a/cart/x.py": "", "b/cart/x.py": ""}), {})

    def test_a_quiet_service_is_an_area_and_a_busy_part_of_it_is_not(self):
        files = {number: ["services/orders/app/main.py"] for number in range(20)}
        self.assertEqual(github.split_folders(files, services={"services/orders": "orders", "services/mail": "mail"}),
                         {"services", "services/orders", "services/mail"})

    def test_names_stay_different(self):
        self.assertEqual(github.name_areas({"docs", "services/docs", "services/cart"}, {"services/docs": "docs", "services/cart": "cart"}),
                         {"": "top-level-files", "docs": "docs", "services/docs": "services-docs", "services/cart": "cart"})


if __name__ == "__main__":
    unittest.main()
