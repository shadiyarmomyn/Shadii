import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish


class PagesTests(unittest.TestCase):
    @patch("publish.refresh")
    @patch("publish.urlopen")
    def test_publish_ui_without_spending_search_quota(self, get, refresh):
        previous = json.dumps({"state": "ready", "jobs": [{"id": "old"}],
                               "updatedAt": "2026-01-16T09:30:00+03:00"}).encode()
        with tempfile.TemporaryDirectory() as directory, patch("sys.stdout", new_callable=io.StringIO):
            cache = Path(directory) / "jobs.json"
            with patch.object(publish, "CACHE", cache):
                get.return_value = io.BytesIO(previous)
                self.assertEqual(publish.reuse_published(), 0)
                self.assertEqual(cache.read_bytes(), previous)
                get.return_value = io.BytesIO(b"not a snapshot")
                self.assertEqual(publish.reuse_published(), 1)
                self.assertEqual(cache.read_bytes(), previous)
                get.side_effect = OSError()
                self.assertEqual(publish.reuse_published(), 1)
        refresh.assert_not_called()

    def test_workflow_runs_only_on_request(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/pages.yml").read_text()
        self.assertNotIn("schedule:", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("python3 publish.py --reuse", workflow)

    @patch("sys.stdout", new_callable=io.StringIO)
    @patch("publish.refresh", side_effect=publish.FeedError("SerpApi HTTP 401"))
    def test_ordinary_failure_blocks_deployment(self, refresh, log):
        self.assertEqual(publish.build("example-key"), 1)
        self.assertIn("::error::SerpApi HTTP 401", log.getvalue())
        self.assertNotIn("example-key", log.getvalue())

    @patch("sys.stdout", new_callable=io.StringIO)
    @patch("publish.refresh", return_value={"jobs": [{"role": "general"}]})
    def test_success_reports_count(self, refresh, log):
        self.assertEqual(publish.build("example-key"), 0)
        self.assertIn("::notice::Google Search: 1", log.getvalue())
