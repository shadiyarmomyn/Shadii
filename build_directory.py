"""Offline hospital list build. Input snapshots and licences are described in data/HOSPITALS.md."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from places import PROVINCES, DISTRICTS, normalize

NETWORKS = {
    "acibadem": "acibadem.com.tr", "medicalpark": "medicalpark.com.tr",
    "memorial": "memorial.com.tr", "medicana": "medicana.com.tr",
    "liv hospital": "livhospital.com", "florence nightingale": "florence.com.tr",
    "dunyagoz": "dunyagoz.com", "lokman hekim": "lokmanhekim.com.tr",
    "medipol": "medipol.com.tr", "bayindir": "bayindirhastanesi.com.tr",
    "kizilay": "kizilaysaglik.com.tr", "kolan": "kolanhastanesi.com.tr",
    "medical point": "medicalpoint.com.tr", "tekden": "tekdenhastaneleri.com",
    "yeditepe universitesi": "yeditepehastanesi.com.tr", "romatem": "romatem.com",
    "academic hospital": "academichospital.com.tr", "adatip": "adatiphastanesi.com",
    "biruni universitesi": "birunihastanesi.com.tr", "emsey": "emseyhospital.com.tr",
    "okan universitesi": "okanhastanesi.com.tr", "vehbi koc vakfi amerikan": "amerikanhastanesi.org",
    "koc universitesi": "kuh.ku.edu.tr", "parkhayat": "parkhayat.com",
    "anadolu saglik merkezi hastanesi": "anadolusaglik.org", "ersoy hastanesi": "ersoyhastanesi.com.tr",
    "veni vidi": "venividigoz.com", "losante": "losante.com.tr",
    "medicabil": "medicabil.com", "bezmialem": "bezmialem.com.tr",
}
DISTRICT_NAMES = {city: {normalize(d): d for d in names} for city, names in DISTRICTS.items()}
ALIASES = {"m kemalpasa": "mustafakemalpasa", "ondokuz mayis": "19 mayis",
           "marmara ereglisi": "marmaraereglisi"}


def district_name(city, value):
    key = normalize(value)
    return DISTRICT_NAMES[city].get(ALIASES.get(key, key), "")


def display_name(name):
    name = " ".join(name.removeprefix("T.C. Sağlık Bakanlığı ").split()).replace("\u0307", "")
    if name.isupper():
        name = name.translate(str.maketrans("Iİ", "ıi")).lower()
        name = re.sub(r"\b\w", lambda m: "İ" if m[0] == "i" else m[0].upper(), name)
        name = re.sub(r"\b(Vm|Sbu|Kbb|Tobb|Tdv|Tıpav|Np|Akm|Ota)\b", lambda m: m[0].upper(), name)
        name = name.replace(" Ve ", " ve ")
    for uncorrected, corrected in (("Hospıtal", "Hospital"), ("Medıcal", "Medical"),
                                    ("Nıghtıngale", "Nightingale"), ("Memorıal", "Memorial"),
                                    ("İnternatıonal", "International"), ("İnternational", "International")):
        name = name.replace(uncorrected, corrected)
    return name.rstrip(".")


def base_records(root):
    records = {}
    for filename, kind in (("ozel_hastaneler", "private"), ("saglik_bakanligi_tesisleri", "state")):
        for entry in json.loads((root / (filename + ".json")).read_text()):
            city = PROVINCES[normalize(entry["il_adi"])]
            name = display_name(entry["kurum_adi"])
            district = district_name(city, entry["ilce_adi"])
            key = normalize(f"{city} {district} {name}")
            uid = hashlib.sha256(key.encode()).hexdigest()[:16]
            records[uid] = dict(id=uid, city=city, district=district, name=name, kind=kind)
    return list(records.values())


def boundaries(root):
    for path in sorted((root / "turkey-geojson/DATA/ilce map").glob("*.json")):
        area = json.loads(path.read_text())
        if not area:
            continue
        province, name = path.stem.split("_", 1)
        city = PROVINCES[normalize(province)]
        for feature in area["features"]:
            geometry = feature["geometry"]
            coords = geometry["coordinates"]
            for poly in coords if geometry["type"] == "MultiPolygon" else [coords]:
                xs, ys = zip(*poly[0])
                yield (min(xs), max(xs), min(ys), max(ys), poly, city, district_name(city, name))


def inside(x, y, ring):
    crossings = 0
    a, b = ring[-1]
    for c, d in ring:
        if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
            crossings += 1
        a, b = c, d
    return crossings % 2


def locate(shapes, x, y, tags):
    for left, right, bottom, top, polygon, city, district in shapes:
        if left <= x <= right and bottom <= y <= top and inside(x, y, polygon[0]):
            if not any(inside(x, y, hole) for hole in polygon[1:]):
                return city, district or district_name(city, tags.get("addr:district", ""))
    city = PROVINCES.get(normalize(tags.get("addr:city", "")))
    return (city, district_name(city, tags.get("addr:district", ""))) if city else ("", "")


def telephone(value):
    digits = re.sub(r"\D", "", value.split(";")[0]).removeprefix("90").lstrip("0")
    if re.fullmatch(r"[2348]\d{9}", digits):
        return "+90" + digits
    return digits if re.fullmatch(r"444\d{4}", digits) else ""


def website(value):
    url = urlsplit(value.strip())
    if (url.scheme in ("http", "https") and url.hostname and url.netloc.lower() == url.hostname
            and re.fullmatch(r"[a-z\d.-]+\.(?:tr|org|net|com|clinic)", url.hostname)
            and not re.search(r"[\s\\]", value) and not url.hostname.endswith("ism.saglik.gov.tr")):
        if re.search(r"\.(?:jpg|png|gif|pdf)$", url.path, re.I):
            return "https://" + url.hostname + "/"
        return url._replace(scheme="https", netloc=url.hostname, query="", fragment="").geturl()
    return ""


def map_records(root):
    shapes = list(boundaries(root))
    for path in sorted((root / "tiles").glob("*.json")):
        for osm, y, x, country, tags in json.loads(path.read_text()):
            if country != "tr" or not tags.get("name") or tags.get("military"):
                continue
            name = display_name(tags["name"])
            if not re.search(r"\b(?:hastane\w*|hastahane\w*|hospital|tip merkezi|sagligi merkezi|poliklinigi)\b",
                             normalize(name)):
                continue
            if re.search(r"\b(?:veteriner|hayvan|eczane|eski|aile sagligi|eczanes[i]?|otopark|hastanesi acil|poliklinikler)\b",
                         normalize(name)) or len(name) < 10:
                continue
            phone = telephone(tags.get("phone") or tags.get("contact:phone", ""))
            site = website(tags.get("website") or tags.get("contact:website", ""))
            street = tags.get("addr:street", "")
            if not (street or site or phone):
                continue
            city, district = locate(shapes, x, y, tags)
            if not city:
                continue
            if street and tags.get("addr:housenumber"):
                street += " No: " + tags["addr:housenumber"]
            yield dict(name=name, city=city, district=district, osm=osm,
                       phone=phone, site=site, street=street)


def simplified(text):
    return (normalize(text).replace("medical park", "medicalpark").replace("dunya goz", "dunyagoz")
            .replace("hastahanesi", "hastanesi").replace("devlet hastanesi", "dh")
            .replace("egitim ve arastirma hastanesi", "eah").replace("egitim arastirma hastanesi", "eah")
            .replace("ilce dh", "dh").replace("entegre dh", "dh").replace("ilce dh", "dh"))


def matches(a, b):
    if a["city"] != b["city"] or (a["district"] and b["district"] and a["district"] != b["district"]):
        return False

    if (a.get("phone") and a.get("street") and a["phone"] == b["phone"]
            and a["street"] == b["street"] and a["district"] == b["district"]):
        return True

    def key(row):
        words = simplified(row["name"])
        # Known differences in registered and public branch names.
        for short, long in (("mecidiyekoy cevre", "cevre"), ("istun sisli kolan", "sisli kolan"),
                            ("acibadem universitesi ozel acibadem atakent", "acibadem universitesi"),
                            ("lokman hekim universitesi ankara", "lokman hekim ankara"),
                            ("sultanbeyli ilce devlet", "sultanbeyli devlet")):
            words = words.replace(short, long)
        words = words.split()
        return [word for word in words if word not in ("ozel", "hastanesi", "hospital", "vm", "hastane")]

    left, right = key(a), key(b)
    if left == right and left and (a["district"] == b["district"] or len(left) > 1):
        return True
    if not a["district"] or a["district"] != b["district"]:
        return False
    local = {normalize(a["city"]), normalize(a["district"])}
    important = set(left) - local
    return bool(important and important == set(right) - local)


def assemble(root):
    directory = base_records(root)
    grouped = defaultdict(list)
    for entry in directory:
        grouped[entry["city"]].append(entry)
    for row in map_records(root):
        candidates = [entry for entry in grouped[row["city"]] if matches(entry, row)]
        if len(candidates) > 1:
            continue
        if candidates:
            entry = candidates[0]
            if "osm" in entry:
                continue
        else:
            entry = dict(id=row["osm"], kind="other", district=row["district"])
            directory.append(entry)
            grouped[row["city"]].append(entry)
        for key, value in row.items():
            if value and not entry.get(key):
                entry[key] = value
    for entry in directory:
        if entry["kind"] == "state":
            continue
        name = simplified(entry["name"])
        for key, site in NETWORKS.items():
            if re.search(rf"\b{key}\b", name):
                domain = urlsplit(entry.get("site", "")).hostname
                if not domain or domain.removeprefix("www.") == site or domain == "www.internationalhospital.com.tr":
                    entry["network"] = site
                break
    return directory


if __name__ == "__main__":
    entries = assemble(Path(sys.argv[1]))
    print("Institutions", len(entries))
    for field in ("district", "osm", "site", "network", "street", "phone"):
        print(field, sum(bool(row.get(field)) for row in entries))
    content = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in entries)
    Path("web/hospitals-data.js").write_text("const hospitals = [\n" + content + "\n];\n")
