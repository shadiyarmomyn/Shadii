import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish


class PagesTests(unittest.TestCase):
    def test_first_deployment_without_key(self):
        with tempfile.TemporaryDirectory() as directory, patch("sys.stdout", new_callable=io.StringIO) as log:
            cache = Path(directory) / "jobs.json"
            with patch.object(publish, "CACHE", cache):
                self.assertEqual(publish.build("", allow_manual=True), 0)
                self.assertEqual(json.loads(cache.read_text()), {"state": "manual", "jobs": [], "updatedAt": None})
                self.assertIn("::warning::", log.getvalue())

    @patch("sys.stdout", new_callable=io.StringIO)
    @patch("publish.refresh", side_effect=publish.FeedError("SerpApi HTTP 401"))
    def test_ordinary_failure_blocks_deployment(self, refresh, log):
        self.assertEqual(publish.build("example-key"), 1)
        self.assertIn("::error::SerpApi HTTP 401", log.getvalue())
        self.assertNotIn("example-key", log.getvalue())

    @patch("sys.stdout", new_callable=io.StringIO)
    @patch("publish.refresh", return_value={"jobs": [{"role": "general"}]})
    def test_success_reports_count(self, refresh, log):
        self.assertEqual(publish.build("example-key", allow_manual=True), 0)
        self.assertIn("::notice::Google Search: 1", log.getvalue())
