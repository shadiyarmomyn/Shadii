"""Test coverage and boundaries of the three independent search groups."""
import unittest
from unittest.mock import patch

import jobs
import postings


def vacancy(url, title="Ambulans Hekimi Aranıyor", snippet="İstanbul için hekim arıyoruz"):
    return jobs.organic_job({"title": title, "link": url, "snippet": snippet})


class SourcesTests(unittest.TestCase):
    def test_each_group_searches_all_specialties_in_three_requests(self):
        self.assertEqual(len(jobs.QUERIES), 3)
        first, other, direct = jobs.QUERIES
        self.assertIn("site:yenibiris.com", first)
        self.assertIn("site:tipilan.com", other)
        self.assertIn("site:isinolsun.com", other)
        self.assertNotIn("kariyer.net", other)
        self.assertIn("-site:kariyer.net", direct)
        for query in jobs.QUERIES:
            for phrase in jobs.POSITIONS.values():
                self.assertIn(phrase, query)

    def test_new_boards(self):
        for url in ("https://isinolsun.com/is-ilani/ambulans-hekimi-123",
                    "https://www.secretcv.com/klinik/ambulans-hekimi-is-ilanlari-1342",
                    "https://www.elemanonline.com.tr/ambulans-hekimi-i1234",
                    "https://www.isbul.net/is-ilani/hekim-1234",
                    "https://tipilan.com/ilan/18842",
                    "https://tr.jooble.org/jdp/1234567",
                    "https://jobs.lever.co/klinik/abcd"):
            with self.subTest(url=url):
                self.assertEqual(vacancy(url)["channel"], "board")

    def test_iskur_requires_an_individual_id_and_ignores_tracking(self):
        base = "https://esube.iskur.gov.tr/Istihdam/AcikIsIlanDetay.aspx"
        first = vacancy(base + "?uiID=00000012345", "Açık İş İlan Detayı", "Pratisyen Hekim")
        self.assertEqual(first["role"], "general")
        self.assertEqual(first["id"], vacancy(base + "?lang=tr&uiID=00000012345")["id"])
        self.assertNotEqual(first["id"], vacancy(base + "?uiID=00000012346")["id"])
        self.assertIsNone(vacancy(base))
        self.assertIsNone(vacancy(base + "?uiID=bad"))
        self.assertIsNone(vacancy(base + "?uiID=00000012345", "Hemşire", "Pratisyen Hekim"))

    def test_classified_and_medical_center(self):
        url = "https://www.sahibinden.com/ilan/is-ilanlari-saglik-ambulans-hekimi-12345678/detay"
        self.assertEqual(vacancy(url)["channel"], "board")
        self.assertIsNone(vacancy("https://www.sahibinden.com/is-ilanlari-saglik"))
        clinic = "https://ornektipmerkezi.com/pratisyen-hekim/"
        self.assertEqual(vacancy(clinic, "Pratisyen Hekim")["channel"], "web")
        self.assertIsNone(vacancy(clinic, "Pratisyen Hekim", "Sağlık bilgileri"))
        self.assertIsNone(vacancy("https://tipilan.com/pratisyen-hekim-is-ilanlari/"))

    def test_reject_category_pages_and_news(self):
        for url in ("https://tipilan.com/", "https://isinolsun.com/is-ilanlari/ambulans-hekimi",
                    "https://www.kariyer.net/pozisyonlar/ambulans-hekimi", "https://instagram.com/clinic/",
                    "https://clinic.com.tr/blog/ambulans-hekimi-nedir", "https://clinic.com.tr/ilanlar/ambulans-hekimi",
                    "https://www.secretcv.com/is-ilanlari/ambulans-hekimi"):
            self.assertIsNone(vacancy(url), url)
        self.assertIsNone(vacancy("https://www.instagram.com/p/abcd/", "Pratisyen hekim", "Tıp Bayramı"))
        self.assertIsNone(vacancy("https://clinic.com.tr/kariyer/ambulans-hekimi", "Ambulans Hekimi", ""))

    @patch("postings.build_opener")
    def test_public_posts_link_only(self, opener):
        employer = vacancy("https://klinik.com.tr/kariyer/ambulans-hekimi")
        social = vacancy("https://www.instagram.com/p/abcd/", "Hastane",
                         "Ankara için Pratisyen Hekim Aranıyor")
        self.assertEqual((employer["channel"], social["channel"]), ("web", "social"))
        self.assertEqual(social["role"], "general")
        self.assertEqual(postings.fetch_postings([employer, social], jobs.JOB_PATHS), {})
        opener.assert_not_called()
