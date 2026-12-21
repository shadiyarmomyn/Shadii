"""Locate Turkish job listings using provinces and a local district index."""
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("ı", "i"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


# Province and district names from turkey-neighbourhoods 4.0.3 (see data/LICENSE-*).
DISTRICTS = json.loads((ROOT / "data/districts.json").read_text(encoding="utf-8"))
PROVINCES = {normalize(name): name for name in DISTRICTS}
BY_DISTRICT = {}
for province, districts in DISTRICTS.items():
    for district in districts:
        BY_DISTRICT.setdefault(normalize(district), {})[province] = district


def parse_place(job, *fields, address=False):
    parts = [v for v in fields if isinstance(v, str) and v]
    words = normalize(" ".join(parts)).split()
    city = next((PROVINCES[w] for w in words if w in PROVINCES), None)
    matches = set()
    for i, word in enumerate(words):
        candidates = BY_DISTRICT.get(word, {})
        if city and city in candidates:
            # Require an address context to avoid matching unrelated words such as "Of".
            nearby = words[max(0, i-3):i+4]
            if address or normalize(city) in nearby:
                matches.add((city, candidates[city]))
        elif not city and len(candidates) == 1 and len(word) >= 4:
            # A unique district can locate a branch, but never infer from a bare
            # hospital name or a word shared by districts of several provinces.
            before = words[i-1] if i else ""
            after = words[i+1] if i + 1 < len(words) else ""
            if (address or before in {"hastanesi", "subesi", "klinik", "merkezi"}
                    or after in {"ilcesi", "ilcesinde", "lokasyonunda", "subesi", "de", "da"}):
                district_city, district = next(iter(candidates.items()))
                matches.add((district_city, district))
    if city:
        if city != job.get("location"):
            job.pop("district", None)
        job["location"] = city
    if len(matches) == 1:
        location, district = next(iter(matches))
        job.update(location=location, district=district)
