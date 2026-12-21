"""Offline tests for public application details and the fallback to search data."""
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import jobs
import postings


def sample(**changes):
    return {
        "title": "Özel Örnek Hastanesi Pratisyen Hekim İş İlanı - Kariyer.net",
        "link": "https://www.kariyer.net/is-ilani/izmir-ornek-1234",
        "snippet": "Buca/İzmir. Genel Nitelikler: Tıp fakültesi mezunu.",
        "date": "Feb 1, 2026",
        **changes,
    }


def html(*blocks):
    return "".join(f'<script type="application/ld+json">{json.dumps(obj)}</script>' for obj in blocks)


class ListingTests(unittest.TestCase):
    def test_search_fallback(self):
        job = jobs.organic_job(sample())
        self.assertEqual(job["position"], "Pratisyen Hekim")
        self.assertEqual(job["company"], "Özel Örnek Hastanesi")
        self.assertEqual(job["location"], "İzmir")
        self.assertEqual(job["district"], "Buca")
        self.assertIn("mezunu", job["requirements"])
        self.assertNotIn("validThrough", job)
        self.assertNotIn("email", job)
        other = jobs.organic_job(sample(title="Pratisyen Hekim - İzmir", snippet=""))
        self.assertNotIn("district", other)
        self.assertNotIn("company", other)

    def test_structured_application_fields_supersede_snippet(self):
        schema = {
            "@type": "JobPosting", "title": "Pratisyen Hekim",
            "datePosted": "2026-01-28", "validThrough": "2026-03-03T09:15:00Z",
            "hiringOrganization": {"name": "Örnek Hastanesi", "telephone": "000"},
            "jobLocation": [{"address": {"addressLocality": "Çankaya", "addressRegion": "Ankara"}}],
            "qualifications": ["<strong>Tıp diploması</strong>"],
            "experienceRequirements": {"description": "En az 2 yıl"},
            "applicationContact": {"email": "hr@example.org", "telephone": "+90 (312) 000-00-00",
                                   "url": "https://example.org/career"},
        }
        data = postings.schema_job(html({"@graph": [schema, {"@type": "BreadcrumbList"}]}))
        job = jobs.organic_job(sample())
        jobs.apply_posting(job, data)
        self.assertEqual((job["company"], job["location"], job["district"]),
                         ("Örnek Hastanesi", "Ankara", "Çankaya"))
        self.assertEqual((job["publishedAt"], job["dateKind"]), ("2026-01-28", "posted"))
        self.assertEqual(job["validThrough"], "2026-03-03T09:15:00+00:00")
        self.assertEqual(job["email"], "hr@example.org")
        self.assertEqual(job["phone"], "+903120000000")
        self.assertEqual(job["hrUrl"], "https://example.org/career")
        self.assertEqual(job["requirements"], "Tıp diploması · En az 2 yıl")

    def test_only_job_specific_contacts(self):
        data = dict(title="Pratisyen Hekim", hiringOrganization={"telephone": "+903120000000"},
                    applicationContact={"url": "javascript:alert(1)", "email": "example.org?subject=hello",
                                        "telephone": "555"},
                    description="site support@example.org")
        job = jobs.organic_job(sample())
        jobs.apply_posting(job, data)
        self.assertFalse({"email", "phone", "hrUrl"}.intersection(job))
        self.assertFalse(postings.hr_link("https://user:password@example.org/"))
        row = sample(snippet="Son Başvuru Tarihi: 31.03.2026. Başvuru: hr@example.org, 0 312 000 00 00")
        job = jobs.organic_job(row)
        self.assertEqual(job["email"], "hr@example.org")
        self.assertEqual(job["phone"], "+903120000000")
        self.assertEqual(job["validThrough"], "2026-03-31")

    def test_ignore_unrelated_or_ambiguous_postings(self):
        row = {"@type": "JobPosting", "title": "Ambulans Şoförü", "datePosted": "2026-03-15"}
        self.assertIsNone(postings.schema_job(html([row, row])))
        self.assertIsNone(postings.schema_job('<script type="application/ld+json">{</script>'))
        job = jobs.organic_job(sample())
        jobs.apply_posting(job, row)
        self.assertEqual(job["dateKind"], "search")

    @patch("postings.time.sleep")
    @patch("postings.read_public")
    def test_respect_robots_and_keep_access_to_known_hosts_only(self, read, sleep):
        job = jobs.organic_job(sample())
        read.return_value = "User-agent: *\nDisallow: /is-ilani/"
        self.assertEqual(postings.fetch_postings([job], jobs.JOB_PATHS), {})
        read.assert_called_once()
        self.assertEqual(read.call_args.args[1], "https://www.kariyer.net/robots.txt")
        read.reset_mock()
        bad = [dict(job, url=url) for url in ("http://www.kariyer.net/is-ilani/a",
                                               "https://example.org/is-ilani/a",
                                               "https://www.kariyer.net/about")]
        self.assertEqual(postings.fetch_postings(bad, jobs.JOB_PATHS), {})
        read.assert_not_called()
        sleep.assert_not_called()

    @patch("postings.time.sleep")
    @patch("postings.read_public")
    @patch("jobs.search")
    def test_blocked_board_keeps_search_result(self, search, read, sleep):
        search.return_value = [sample()]
        read.side_effect = ["User-agent: *\nAllow: /", HTTPError("site", 403, "Forbidden", {}, None)]
        data = jobs.snapshot("test", include_details=True)
        self.assertEqual(len(data["jobs"]), 1)
        self.assertNotIn("detailsSource", data["jobs"][0])
        self.assertEqual(read.call_count, 2)

    @patch("postings.time.sleep")
    @patch("postings.read_public")
    @patch("jobs.search")
    def test_one_detail_fetch_per_distinct_listing(self, search, read, sleep):
        search.return_value = [sample()]
        read.side_effect = ["User-agent: *\nAllow: /", html({"@type": "JobPosting",
                            "title": "Pratisyen Hekim", "validThrough": "2026-03-10"})]
        data = jobs.snapshot("test", include_details=True)
        job, = data["jobs"]
        self.assertEqual(job["validThrough"], "2026-03-10")
        self.assertEqual(job["detailsSource"], "listing")
        self.assertEqual(read.call_count, 2)


if __name__ == "__main__":
    unittest.main()
