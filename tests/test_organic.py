"""Google Search result conversion, using local sample data only."""
import unittest

import jobs


def result(**changes):
    return {
        "title": "Pratisyen Hekim İş İlanı - Kariyer.net",
        "link": "https://www.kariyer.net/is-ilani/clinic-pratisyen-hekim-1234",
        "snippet": "Kliniğimiz için İstanbul ilinde görev alacak hekim arıyoruz.",
        **changes,
    }


class OrganicJobTests(unittest.TestCase):
    def test_posting_from_turkish_job_site(self):
        row = result()
        job = jobs.organic_job(row)
        self.assertEqual(job["role"], "general")
        self.assertIn("Pratisyen Hekim", job["title"])
        self.assertEqual(job["location"], "İstanbul")
        self.assertEqual(job["url"], row["link"])
        self.assertEqual(job["source"], "kariyer.net")
        self.assertTrue(job["id"])
        self.assertEqual(job["id"], jobs.organic_job(row)["id"])

    def test_unspecified_province(self):
        job = jobs.organic_job(result(snippet="Özel hastanemize pratisyen hekim aranıyor."))
        self.assertEqual(job["location"], "Türkiye")

    def test_title_location_beats_snippet_and_tracking_does_not_change_id(self):
        link = "https://tr.linkedin.com/jobs/view/ambulans-hekimi-1234"
        row = result(title="Ambulans Hekimi (Ankara)", link=link)
        job = jobs.organic_job(row)
        self.assertEqual(job["role"], "ambulance")
        self.assertEqual(job["location"], "Ankara")
        row["link"] += "?utm_source=test"
        self.assertEqual(jobs.organic_job(row)["id"], job["id"])

    def test_indeed_job_key_required_and_distinguishes_postings(self):
        link = "https://tr.indeed.com/viewjob"
        row = result(title="Acil Servis Hekimi", link=link)
        self.assertIsNone(jobs.organic_job(row))
        first = jobs.organic_job(dict(row, link=link + "?jk=abcd1234"))
        second = jobs.organic_job(dict(row, link=link + "?jk=abcd5678"))
        self.assertEqual(first["role"], "emergency")
        self.assertNotEqual(first["id"], second["id"])

    def test_rejects_listing_pages_and_untrusted_links(self):
        for link in (
            "https://www.kariyer.net/is-ilanlari/pratisyen+hekim",
            "https://www.kariyer.net/is-ilanlari?kw=Pratisyen+Hekim",
            "https://www.kariyer.net.evil.example/is-ilani/clinic-pratisyen-hekim-1234",
            "https://fakekariyer.net/is-ilani/clinic-pratisyen-hekim-1234",
            "https://www.kariyer.net@evil.example/is-ilani/clinic-pratisyen-hekim-1234",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "",
        ):
            with self.subTest(link=link):
                self.assertIsNone(jobs.organic_job(result(link=link)))

    def test_paramedic_is_not_a_physician_vacancy(self):
        row = result(
            title="Ambulans Paramedik İş İlanı - Kariyer.net",
            link="https://www.kariyer.net/is-ilani/clinic-ambulans-paramedik-1234",
            snippet="İstanbul'da ambulans hekimi ile çalışacak paramedik arıyoruz.",
        )
        self.assertIsNone(jobs.organic_job(row))


if __name__ == "__main__":
    unittest.main()
