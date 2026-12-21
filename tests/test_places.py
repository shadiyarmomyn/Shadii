"""Verify title patterns and province/district relationships separately from network access."""
import json
import unittest

import jobs
import places


def listing(title, slug):
    return jobs.organic_job({
        "title": title, "link": f"https://www.kariyer.net/is-ilani/{slug}-1234"
    })


class PlaceTests(unittest.TestCase):
    def test_provinces_match_filters(self):
        script = (jobs.WEB / "provinces.js").read_text(encoding="utf-8")
        names = json.loads(script.removeprefix("const provinces = ").strip().removesuffix(";"))
        self.assertEqual(set(places.DISTRICTS), set(names))
        self.assertEqual(sum(map(len, places.DISTRICTS.values())), 973)

    def test_known_district_in_hospital_slug(self):
        job = listing("Gece Staff Pratisyen Hekim Özel Örnek Hastanesi ...",
                      "ozel-ornek-hastanesi-esenler-gece-staff-pratisyen-hekim")
        self.assertEqual(job["company"], "Özel Örnek Hastanesi…")
        self.assertEqual((job["location"], job["district"]), ("İstanbul", "Esenler"))
        self.assertEqual(job["position"], "Gece Staff Pratisyen Hekim")

    def test_company_name_does_not_override_position(self):
        job = listing("Örnek Ambulans Servisi Pratisyen Hekim İş İlanı", "ornek-ambulans-servisi-pratisyen-hekim")
        self.assertEqual(job["role"], "general")
        self.assertEqual(job["company"], "Örnek Ambulans Servisi")

    def test_brand_after_position_and_explicit_date(self):
        job = listing("Örnek Pratisyen Hekim İş İlanı - 09.12.2026", "ornek-pratisyen-hekim")
        self.assertEqual(job["company"], "Örnek")
        self.assertEqual(job["publishedAt"], "2026-12-09")
        job = listing("Pratisyen Hekim ( Acil Hekim) Örnek Fizik Tedavi ...",
                      "ornek-fizik-tedavi-hizmetleri-pratisyen-hekim-acil-hekim")
        self.assertEqual(job["company"], "Örnek Fizik Tedavi…")
        self.assertEqual(job["position"], "Pratisyen Hekim (Acil Hekim)")

    def test_ambiguous_district_or_non_address(self):
        for phrase in ("Merkez ilçesinde", "Fatih Hastanesi", "Özel Hastanesi Edremit", "Kale"):
            job = {}
            places.parse_place(job, phrase)
            self.assertNotIn("district", job)
            self.assertNotIn("location", job)
        job = {}
        places.parse_place(job, "İstanbul / Tam zamanlı")
        self.assertNotIn("district", job)

    def test_accent_insensitive_district(self):
        job = {}
        places.parse_place(job, "cigli / izmir")
        self.assertEqual(job, {"location": "İzmir", "district": "Çiğli"})
