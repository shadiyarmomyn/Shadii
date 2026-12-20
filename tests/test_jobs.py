"""Offline tests for the vacancy feed and daily refresh."""
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import app
import jobs


def vacancy(**changes):
    return {
        "title": "Pratisyen Hekim",
        "company_name": "Test Hastanesi",
        "location": "Kadıköy/İstanbul",
        "apply_options": [{"link": "https://www.example.org/job/1"}],
        **changes,
    }


class VacancyTests(unittest.TestCase):
    def test_role_variants(self):
        for title, expected in [
            ("PRATİSYEN HEKİM", "general"),
            ("Pratisyen Tabip", "general"),
            ("Ambulans Doktoru", "ambulance"),
            ("Acil Servis Hekimi", "emergency"),
            ("Acil Hekimi", "emergency"),
            ("Pratisyen Diş Hekimi", None),
            ("Ambulans Şoförü", None),
            ("Acil Servis Hemşiresi", None),
            ("Hekim Asistanı (Acil Servis)", None),
            ("Veteriner Hekim", None),
        ]:
            with self.subTest(title=title):
                self.assertEqual(jobs.classify(title), expected)

    def test_location_filter(self):
        for place in ("Şanlıurfa", "Kadıköy/İstanbul", "Izmir", "Türkiye", "Turkey"):
            with self.subTest(place=place):
                self.assertEqual(jobs.extract(vacancy(location=place))["location"], place)
        for place in ("", "Berlin, Germany", "Zürich"):
            with self.subTest(place=place):
                self.assertIsNone(jobs.extract(vacancy(location=place)))

    def test_unsafe_links_rejected_and_share_link_used_as_fallback(self):
        row = vacancy(apply_options=[{"link": link} for link in (
            "javascript:alert(1)", "https:///invalid", "http://example.org",
            "https://user@host.test/", "https://[broken", None,
        )])
        self.assertIsNone(jobs.extract(row))
        row["share_link"] = "https://example.org/posting"
        job = jobs.extract(row)
        self.assertEqual(job["url"], row["share_link"])
        self.assertEqual(job["source"], "example.org")

    @patch("jobs.search")
    def test_snapshot_merges_duplicate_queries_and_preserves_distinct_cities(self, search):
        search.side_effect = [
            [vacancy(job_id="one")],
            [vacancy(job_id="two", title="PRATİSYEN HEKİM")],
            [vacancy(location="Antalya")],
        ]
        data = jobs.snapshot("test-key")
        self.assertEqual([call.args[0] for call in search.call_args_list], list(jobs.QUERIES))
        self.assertEqual(data["state"], "ready")
        self.assertEqual(len({item["id"] for item in data["jobs"]}), 2)
        self.assertEqual(len(data["jobs"]), 2)
        self.assertNotIn("test-key", json.dumps(data))
        self.assertEqual(datetime.fromisoformat(data["updatedAt"]).utcoffset(), timedelta(hours=3))


class SearchTests(unittest.TestCase):
    @patch("jobs.urlopen")
    def test_turkish_search(self, request):
        request.return_value = io.BytesIO(json.dumps({"jobs_results": [vacancy()]}).encode())
        self.assertEqual(jobs.search("Ambulans Hekimi", "test-key"), [vacancy()])
        url = urlsplit(request.call_args.args[0])
        params = parse_qs(url.query)
        self.assertEqual((url.scheme, url.hostname), ("https", "serpapi.com"))
        self.assertEqual(params["engine"], ["google_jobs"])
        self.assertEqual(params["gl"], ["tr"])
        self.assertEqual(params["q"], ["Ambulans Hekimi Türkiye"])
        self.assertNotIn("location", params)

    @patch("jobs.urlopen")
    def test_bad_request_shows_only_safe_category(self, request):
        request.side_effect = HTTPError("https://example.org", 400, "bad request", {},
                                        io.BytesIO(b'{"error":"Unsupported location test-key"}'))
        with self.assertRaises(jobs.FeedError) as error:
            jobs.search("Acil", "test-key")
        self.assertEqual(str(error.exception), "SerpApi HTTP 400 (location)")

    @patch("jobs.urlopen")
    def test_no_credentials_no_request(self, request):
        with self.assertRaises(jobs.FeedError):
            jobs.snapshot("")
        request.assert_not_called()

    @patch("jobs.urlopen")
    def test_empty_results_are_valid(self, request):
        for reply in ({"jobs_results": []}, {"error": "Google hasn't returned any results for this query."}):
            request.return_value = io.BytesIO(json.dumps(reply).encode())
            self.assertEqual(jobs.search("Acil", "test-key"), [])

    @patch("jobs.urlopen")
    def test_malformed_response_and_api_errors_do_not_leak_credentials(self, request):
        for payload in (b"not JSON", b"[]", b'{"jobs_results":[null]}', b'{"error":"Bad key: test-key"}'):
            request.return_value = io.BytesIO(payload)
            with self.assertRaises(jobs.FeedError) as error:
                jobs.search("Acil", "test-key")
            self.assertNotIn("test-key", str(error.exception))

        request.side_effect = HTTPError("https://example.org/?key=test-key", 429, "limit", {}, None)
        with self.assertRaises(jobs.FeedError) as error:
            jobs.search("Acil", "test-key")
        self.assertNotIn("test-key", str(error.exception))


class RefreshTests(unittest.TestCase):
    def test_daily_boundary_in_istanbul(self):
        target = datetime(2026, 1, 1, 8, tzinfo=jobs.ISTANBUL)
        self.assertEqual(app.last_run_time(target - timedelta(seconds=1)), target - timedelta(days=1))
        self.assertEqual(app.last_run_time(target), target)
        self.assertEqual(app.last_run_time(target + timedelta(hours=12)), target)

    @patch("app.refresh")
    @patch("app.time.sleep", side_effect=[None, None, StopIteration])
    @patch("app.datetime", wraps=datetime)
    def test_scheduler_uses_cached_feed_until_next_daily_refresh(self, clock, sleep, refresh):
        target = datetime(2026, 1, 2, 8, tzinfo=jobs.ISTANBUL)
        previous = (target - timedelta(days=1)).isoformat()
        server = SimpleNamespace(feed={"updatedAt": previous, "jobs": []})
        clock.now.side_effect = [target - timedelta(seconds=30), target, target + timedelta(seconds=30)]
        refresh.return_value = {"updatedAt": target.isoformat(), "jobs": [], "state": "ready"}
        with self.assertRaises(StopIteration):
            app.scheduler(server, "test-key")
        self.assertEqual(sleep.call_count, 3)
        refresh.assert_called_once_with("test-key")
        self.assertEqual(server.feed, refresh.return_value)

    @patch("jobs.search")
    def test_failed_second_query_preserves_previous_snapshot(self, search):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "jobs.json"
            with patch.object(app, "WEB", Path(directory)), patch.object(app, "CACHE", cache):
                self.assertIsNone(app.cached()["updatedAt"])
                search.return_value = [vacancy()]
                previous = app.refresh("test-key")
                self.assertEqual(app.cached(), previous)
                search.side_effect = [[vacancy(location="Bursa")], jobs.FeedError("network")]
                with self.assertRaises(jobs.FeedError):
                    app.refresh("test-key")
                self.assertEqual(app.cached(), previous)
                self.assertEqual(list(cache.parent.iterdir()), [cache])
                cache.write_text("{", encoding="utf-8")
                self.assertIsNone(app.cached()["updatedAt"])


if __name__ == "__main__":
    unittest.main()
