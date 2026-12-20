"""Publication precision, provenance and relative dates from offline search fixtures."""
import io
import json
import unittest
from datetime import datetime
from unittest.mock import patch

import jobs


def posting(**fields):
    return {
        "title": "Pratisyen Hekim",
        "link": "https://www.kariyer.net/is-ilani/pratisyen-hekim-1234",
        **fields,
    }


class DateTests(unittest.TestCase):
    def test_posted_date_takes_priority_and_preserves_id(self):
        original = jobs.organic_job(posting())
        for field in ("datePosted", "date_posted"):
            row = posting(**{field: "2026-04-05", "date": "12 Nis 2026"})
            job = jobs.organic_job(row)
            self.assertEqual(job["id"], original["id"])
            self.assertEqual(job["publishedAt"], "2026-04-05")
            self.assertEqual(job["dateKind"], "posted")

    def test_time_kept_only_with_explicit_offset(self):
        for value, expected in [
            ("2026-04-05T07:42:15+03:00", "2026-04-05T07:42:15+03:00"),
            ("2026-04-05T04:42:15Z", "2026-04-05T04:42:15+00:00"),
            ("2026-04-05T07:42:15", "2026-04-05"),
        ]:
            with self.subTest(value=value):
                self.assertEqual(jobs.organic_job(posting(datePosted=value))["publishedAt"], expected)

    def test_search_date_formats_and_fallback_after_invalid_posting_date(self):
        for value in ("2024-02-29", "29.02.2024", "29/2/2024", "29 Şubat 2024",
                      "29 Şub 2024", "Feb 29, 2024", "February 29, 2024"):
            with self.subTest(value=value):
                job = jobs.organic_job(posting(datePosted="not available", date=value))
                self.assertEqual(job["dateKind"], "search")
                self.assertEqual(job["publishedAt"], "2024-02-29")

    def test_invalid_or_missing_date_stays_unknown(self):
        for value in (None, "", "yakında", "31 Nisan 2025", "2025-02-29", "23 May", 2025):
            with self.subTest(value=value):
                job = jobs.organic_job(posting(date=value, snippet="2026-10-12"))
                self.assertNotIn("publishedAt", job)
                self.assertNotIn("dateKind", job)

    @patch("jobs.urlopen")
    def test_relative_dates_use_cached_search_creation_time_in_istanbul(self, request):
        # 00:30 local time on 31 March.
        cases = [("2 gün önce", "2024-03-29"), ("3 days ago", "2024-03-28"),
                 ("1 saat önce", "2024-03-30"), ("30 minutes ago", "2024-03-31"),
                 ("bir hafta önce", "2024-03-24"), ("a month ago", "2024-02-29"),
                 ("Dün", "2024-03-30"), ("today", "2024-03-31")]
        response = {
            "search_metadata": {"created_at": "2024-03-30 21:30:00 UTC"},
            "organic_results": [posting(date=value) for value, _ in cases],
        }
        request.return_value = io.BytesIO(json.dumps(response).encode())
        rows = jobs.search("Pratisyen Hekim", "test-key")
        self.assertEqual(len(rows), len(cases))
        for row, (value, expected) in zip(rows, cases):
            with self.subTest(value=value):
                job = jobs.organic_job(row)
                self.assertEqual(job["dateKind"], "approx")
                self.assertEqual(job["publishedAt"], expected)
                self.assertNotIn("_retrieved_at", job)

    @patch("jobs.datetime", wraps=datetime)
    def test_relative_posted_date_is_approximate(self, clock):
        clock.now.return_value = datetime(2026, 1, 1, 13, tzinfo=jobs.ISTANBUL)
        job = jobs.organic_job(posting(date_posted="1 day ago"))
        self.assertEqual(job["publishedAt"], "2025-12-31")
        self.assertEqual(job["dateKind"], "approx")


if __name__ == "__main__":
    unittest.main()
