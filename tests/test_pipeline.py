import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import Repo

from lore import pipeline


class PipelineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name)
        for name in ("hr", "services", "pull_requests", "tickets", "documents", "access", "slack"):
            (self.source / f"{name}.json").write_text("[]", encoding="utf-8")
        (self.source / "access.json").write_text("{}", encoding="utf-8")
        (self.source / "repos").mkdir()

    def collected(self, model_ready=True):
        """Prepare once, and say whether everything was collected again."""
        with patch.object(pipeline, "collect", wraps=pipeline.collect) as collect, \
             patch.object(pipeline, "understand_all", return_value=model_ready):
            db, _ = pipeline.prepare(self.source)
            db.close()
        return collect.called

    def test_nothing_is_collected_again_without_a_change(self):
        self.assertTrue(self.collected())
        self.assertFalse(self.collected())

    def test_a_changed_source_is_collected_again(self):
        self.collected()
        (self.source / "tickets.json").write_text(
            json.dumps([{"id": "A-1", "title": "New", "team": "Reports"}]), encoding="utf-8")
        self.assertTrue(self.collected())

    def test_without_the_model_it_tries_again(self):
        self.assertTrue(self.collected(model_ready=False))
        self.assertTrue(self.collected())


if __name__ == "__main__":
    unittest.main()
