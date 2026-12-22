"""Check checked-in public directory data and the importer's matching rules."""
import json
from pathlib import Path
import re
import unittest

from build_directory import matches, telephone, website
from hospital_contacts import collect
from places import DISTRICTS


def js_data(file):
    source = (Path(__file__).resolve().parents[1] / "web" / file).read_text(encoding="utf-8")
    return json.loads(source.split("=", 1)[1].strip().removesuffix(";"))


class DirectoryTests(unittest.TestCase):
    def test_country_coverage_and_ids(self):
        rows = js_data("hospitals-data.js")
        self.assertEqual(set(row["city"] for row in rows), set(DISTRICTS))
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        for row in rows:
            self.assertTrue(row["name"].strip())
            self.assertRegex(row["id"], r"^[a-z0-9]+$")
            if row["district"]:
                self.assertIn(row["district"], DISTRICTS[row["city"]])
            if "phone" in row:
                self.assertEqual(telephone(row["phone"]), row["phone"])
            if "site" in row:
                self.assertEqual(website(row["site"]), row["site"])
            if "network" in row:
                self.assertRegex(row["network"], r"^[a-z0-9.-]+\.[a-z]+$")
            if "osm" in row:
                self.assertRegex(row["osm"], r"^[nwr]\d+$")

    def test_published_contact_types(self):
        contacts = js_data("contacts.js")
        for domain, info in contacts.items():
            for field, value in info.items():
                if field in ("hrPhone", "phone"):
                    self.assertEqual(telephone(value), value)
                elif field in ("hrEmail", "email"):
                    self.assertRegex(value, r"^[a-z]+@" + re.escape(domain) + "$")
                else:
                    self.assertRegex(value, r"^https://[a-z0-9.-]+/[^\s\\]*$")

    def test_only_matching_organizations_in_same_district(self):
        row = dict(city="İstanbul", district="Şişli", name="Özel Şişli Kolan International Hospital Hastanesi")
        same = dict(row, name="İSTÜN Şişli Kolan International Hospital")
        self.assertTrue(matches(row, same))
        self.assertFalse(matches(row, dict(same, district="Bakırköy")))
        self.assertFalse(matches(row, dict(same, city="Ankara")))
        self.assertFalse(matches(row, dict(same, name="Şişli Devlet Hastanesi")))

    def test_website_and_switchboard_validation(self):
        for value in ("javascript:alert(1)", "https://foo@wrong.com", "https://bad.net:81", "https://bad.net/\\"):
            self.assertFalse(website(value))
        self.assertEqual(telephone("(0212) 123 45 67"), "+902121234567")
        self.assertEqual(telephone("444 12 34"), "4441234")
        self.assertFalse(telephone("0532 123 45 67"))  # exclude personal mobiles

    def test_general_and_hr_contacts_are_separate(self):
        info = {}
        collect('''<a href="/kariyer">İnsan Kaynakları</a>
            <a href="mailto:info@ornekhastane.com">Bilgi</a> ik@ornekhastane.com
            <a href="tel:02121234567">Santral</a>
            <a href="tel:02121230000">İnsan Kaynakları</a>
            <a href="https://www.instagram.com/ornekhastane/">Instagram</a>
            <a href="https://example.org/insan-kaynaklari/">İK</a>''', "www.ornekhastane.com", info)
        self.assertEqual(info, dict(phone="+902121234567", hrPhone="+902121230000",
                                    email="info@ornekhastane.com", hrEmail="ik@ornekhastane.com",
                                    hrUrl="https://www.ornekhastane.com/kariyer",
                                    instagram="https://www.instagram.com/ornekhastane/"))

    def test_no_personal_mailboxes_or_unrelated_domains(self):
        info = {}
        collect('''<a href="https://ornekhastane.com.invalid/kariyer">İK</a>
            <a href="https://instagram.com/p/abcdef/">Post</a>
            person.ik@ornekhastane.com <a href="mailto:ik@example.net">İK</a>
            <a href="mailto:user@ornekhastane.com">Doktor</a>''', "www.ornekhastane.com", info)
        self.assertEqual(info, {})
