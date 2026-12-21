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
        "snippet": "Kadıköy/İstanbul",
        "link": "https://www.kariyer.net/is-ilani/clinic-pratisyen-hekim-1234",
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

    def test_provinces(self):
        for place, expected in [("Şanlıurfa", "Şanlıurfa"), ("Kadıköy/İstanbul", "İstanbul"),
                                ("Izmir", "İzmir"), ("", "Türkiye")]:
            with self.subTest(place=place):
                self.assertEqual(jobs.organic_job(vacancy(snippet=place))["location"], expected)

    def test_unsafe_links_rejected(self):
        for link in ("javascript:alert(1)", "https:///invalid", "http://example.org",
                     "https://user@host.test/", "https://[broken", None):
            self.assertIsNone(jobs.organic_job(vacancy(link=link)))

    @patch("jobs.search")
    def test_snapshot_merges_duplicate_queries_and_preserves_distinct_cities(self, search):
        search.side_effect = [
            [vacancy()],
            [vacancy(link=vacancy()["link"] + "?ref=test", title="PRATİSYEN HEKİM")],
            [vacancy(snippet="Antalya", link="https://www.eleman.net/is-ilani/pratisyen-hekim-i456")],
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
        request.return_value = io.BytesIO(json.dumps({"organic_results": [vacancy()]}).encode())
        self.assertEqual(jobs.search("Ambulans Hekimi", "test-key"), [vacancy()])
        url = urlsplit(request.call_args.args[0])
        params = parse_qs(url.query)
        self.assertEqual((url.scheme, url.hostname), ("https", "serpapi.com"))
        self.assertEqual(params["engine"], ["google"])
        self.assertEqual(params["gl"], ["tr"])
        self.assertIn('"Ambulans Hekimi"', params["q"][0])
        self.assertIn("site:kariyer.net/is-ilani/", params["q"][0])
        self.assertEqual(params["tbs"], ["qdr:m"])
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
        for reply in ({"organic_results": []}, {"error": "Google hasn't returned any results for this query."}):
            request.return_value = io.BytesIO(json.dumps(reply).encode())
            self.assertEqual(jobs.search("Acil", "test-key"), [])

    @patch("jobs.urlopen")
    def test_malformed_response_and_api_errors_do_not_leak_credentials(self, request):
        for payload in (b"not JSON", b"[]", b'{"organic_results":[null]}', b'{"error":"Bad key: test-key"}'):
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

    @patch("postings.fetch_postings", return_value={})
    @patch("jobs.search")
    def test_failed_second_query_preserves_previous_snapshot(self, search, fetch_postings):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "jobs.json"
            with patch.object(app, "WEB", Path(directory)), patch.object(app, "CACHE", cache):
                self.assertIsNone(app.cached()["updatedAt"])
                search.return_value = [vacancy()]
                previous = app.refresh("test-key")
                self.assertEqual(app.cached(), previous)
                search.side_effect = [[vacancy(snippet="Bursa")], jobs.FeedError("network")]
                with self.assertRaises(jobs.FeedError):
                    app.refresh("test-key")
                self.assertEqual(app.cached(), previous)
                self.assertEqual(list(cache.parent.iterdir()), [cache])
                cache.write_text("{", encoding="utf-8")
                self.assertIsNone(app.cached()["updatedAt"])


if __name__ == "__main__":
    unittest.main()
