"""Fetch a daily, deduplicated snapshot of Turkish physician vacancies."""
import hashlib
import json
import re
import unicodedata
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

import postings

WEB = Path(__file__).resolve().parent / "web"
ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")
QUERIES = ("Pratisyen Hekim", "Ambulans Hekimi", "Acil Servis Hekimi")
JOB_PATHS = {
    "kariyer.net": "/is-ilani/",
    "eleman.net": "/is-ilani/",
    "yenibiris.com": "/is-ilani/",
    "tr.linkedin.com": "/jobs/view/",
    "tr.indeed.com": "/viewjob",
}
SITES = " OR ".join(f"site:{domain}{path}" for domain, path in JOB_PATHS.items())


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("ı", "i"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


# Keep one JSON array for the filter and offline (file://) browser use.
province_script = (WEB / "provinces.js").read_text(encoding="utf-8").strip()
PROVINCES = json.loads(province_script.removeprefix("const provinces = ").removesuffix(";"))
PROVINCE_NAMES = {normalize(p): p for p in PROVINCES}
MONTHS = {
    alias: number
    for names in ("ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik",
                  "january february march april may june july august september october november december")
    for number, name in enumerate(names.split(), 1)
    for alias in (name, name[:3])
}
MONTHS["sept"] = 9


def absolute_date(value):
    """Keep a clock time only when the source gives both a time and its offset."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}.*", value):
        stamp = datetime.fromisoformat(value.replace(" UTC", "+00:00").replace("Z", "+00:00"))
        return stamp.isoformat() if stamp.tzinfo else stamp.date().isoformat()
    parts = normalize(value).split()
    if len(parts) != 3:
        return None
    first, second, last = parts
    if re.fullmatch(r"\d{4}", first):
        return date(int(first), int(second), int(last)).isoformat()
    if not re.fullmatch(r"\d{4}", last):
        return None
    if first in MONTHS:
        first, second = second, first
    month = MONTHS[second] if second in MONTHS else int(second)
    return date(int(last), month, int(first)).isoformat()


def relative_date(value, reference):
    """Resolve search labels to approximate Istanbul dates, never invented times."""
    words = normalize(value)
    if words in ("bugun", "today", "just now", "az once"):
        return reference.date()
    if words in ("dun", "yesterday"):
        return reference.date() - timedelta(days=1)
    match = re.fullmatch(r"(\d{1,4}|a|an|one|bir) ([a-z]+) (?:once|ago)", words)
    if not match:
        return None
    count, unit = match.groups()
    n = int(count) if count.isdigit() else 1
    durations = {"dakika": "minutes", "minute": "minutes", "saat": "hours", "hour": "hours",
                 "gun": "days", "day": "days", "hafta": "weeks", "week": "weeks"}
    unit = unit.removesuffix("s")
    if unit in durations:
        return (reference - timedelta(**{durations[unit]: n})).date()
    if unit in ("ay", "month", "yil", "year"):
        months = n * 12 if unit in ("yil", "year") else n
        year, index = divmod(reference.year * 12 + reference.month - 1 - months, 12)
        return date(year, index + 1, min(reference.day, monthrange(year, index + 1)[1]))
    return None


def publication(row):
    for field in ("datePosted", "date_posted", "date"):
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            exact = absolute_date(value.strip())
            if exact:
                return dict(publishedAt=exact, dateKind="search" if field == "date" else "posted")
            estimate = relative_date(value, row.get("_retrieved_at") or datetime.now(ISTANBUL))
            if estimate:
                return dict(publishedAt=estimate.isoformat(), dateKind="approx")
        except (ValueError, OverflowError):
            continue
    return {}


def classify(title):
    words = normalize(title)
    if not re.search(r"\b(?:hekim|doktor|tabip|tabib)\w*\b", words):
        return None
    if re.search(r"\b(?:dis hekim|veteriner|hemsire|paramedik|sofor|teknisyen|asistan|att)\w*\b", words):
        return None
    if re.search(r"\bambulans\b", words):
        return "ambulance"
    if re.search(r"\bacil\b", words):
        return "emergency"
    if re.search(r"\bpratisyen\b", words):
        return "general"
    return None


def safe_url(value):
    if not isinstance(value, str) or not value.startswith("https://"):
        return False
    try:
        parsed = urlsplit(value)
        return bool(parsed.hostname and not parsed.username and "\\" not in value
                    and not re.search(r"\s", value))
    except ValueError:
        return False



POSITIONS = {
    "general": "Pratisyen Hekim",
    "ambulance": "Ambulans Hekimi",
    "emergency": "Acil Servis Hekimi",
}
ROLE_WORDS = re.compile(
    r"\b(?:pratisyen|ambulans|acil(?: servis)?)\s+(?:hekim|doktor|tabip|tabib)\w*\b", re.I)
EMPLOYER = re.compile(
    r"\b(?:hastane\w*|klini[kğ]\w*|sağlık|hastanesi|tıp merkezi|medical|medikal|"
    r"hospital|poliklinik\w*|ambulans|hizmetleri|OSGB|A\.?Ş\.?|Ltd|grubu|vakfı)\b", re.I)


def employer_from_title(title):
    # Keep only employer-like names in known board formats.
    match = re.match(r"(.{2,100}?)\s+şirketi\s+.+?konumunda\s+", title, re.I)
    if match:
        return match[1].strip()
    role = ROLE_WORDS.search(title)
    if not role:
        return ""
    before = title[:role.start()].strip(" -|–·,")
    after = re.split(r"\s+[-|–·]\s+", title[role.end():])
    for part in [before, *after]:
        part = part.strip(" -|–·,")
        if not EMPLOYER.search(part) or len(part) > 105 or re.search(r"\.{2}|…|iş ilan|aranıyor", part, re.I):
            continue
        return part
    return ""


def parse_place(job, *fields):
    parts = [v for v in fields if isinstance(v, str) and v]
    if not parts:
        return
    words = normalize(" ".join(parts)).split()
    city = next((PROVINCE_NAMES[w] for w in words if w in PROVINCE_NAMES), None)
    if city:
        job["location"] = city
    city = job["location"]
    if city == "Türkiye":
        return
    for value in parts:
        # Only use explicit district/province pairs from the listing.
        for match in re.finditer(r"\b([a-zçğıöşüâî-]+)\s*/\s*([a-zçğıöşüâî-]+)\b", value, re.I):
            for a, b in (match.groups(), match.groups()[::-1]):
                if (normalize(a) == normalize(city) and normalize(b) not in PROVINCE_NAMES
                        and normalize(b) not in {"turkiye", "turkey", "tr"}):
                    job["district"] = b
                    return


def set_deadline(job, value):
    if isinstance(value, str):
        try:
            deadline = absolute_date(value.strip())
            if deadline:
                job["validThrough"] = deadline
        except (ValueError, OverflowError):
            pass


def extract_description(job, data, description):
    requirements = postings.requirements(data, description)
    if requirements:
        job["requirements"] = requirements
    job.update(postings.contacts(data, description))
    deadline = re.search(r"son başvuru (?:tarihi|günü)\s*[:\-]?\s*"
                         r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{1,2} \w+ \d{4})", description, re.I)
    if deadline:
        set_deadline(job, deadline[1])
    set_deadline(job, data.get("validThrough"))


def apply_posting(job, data):
    """Prefer verified schema fields over the Google search excerpt."""
    position = postings.text(data.get("title"))
    if classify(position) != job["role"]:
        return
    job["position"] = position
    employer = next(iter(postings.values(data.get("hiringOrganization"))), None)
    company = postings.text(employer.get("name") if isinstance(employer, dict) else employer)
    if company:
        job["company"] = company
    for place in postings.values(data.get("jobLocation")):
        if not isinstance(place, dict):
            continue
        address = place.get("address")
        if isinstance(address, dict):
            region = postings.text(address.get("addressRegion"))
            locality = postings.text(address.get("addressLocality"))
            if region or locality:
                job.pop("district", None)
                parse_place(job, region, locality)
                for province, district in [(region, locality), (locality, region)]:
                    if (normalize(province) in PROVINCE_NAMES and district
                            and normalize(district) not in PROVINCE_NAMES
                            and normalize(district) not in {"turkiye", "turkey", "tr"}):
                        job["district"] = district
                break
        elif isinstance(address, str):
            parse_place(job, address)
            break
    job.update(publication({"datePosted": data.get("datePosted")}))
    extract_description(job, data, postings.text(data.get("description"), 6000))
    job["detailsSource"] = "listing"


def organic_job(row):
    """Only link to individual listings on Turkish job boards."""
    title = str(row.get("title") or "").strip()
    role = classify(title)
    url = row.get("link")
    if not role or not safe_url(url):
        return None
    parsed = urlsplit(url)
    source = parsed.hostname.removeprefix("www.")
    prefix = JOB_PATHS.get(source)
    if not prefix or not parsed.path.startswith(prefix) or parsed.netloc != parsed.hostname:
        return None
    if source == "tr.indeed.com":
        if parsed.path != prefix or not re.search(r"(?:^|&)jk=[a-zA-Z0-9]+", parsed.query):
            return None
    elif not parsed.path[len(prefix):].strip("/"):
        return None

    identity = source + parsed.path.rstrip("/")
    if source == "tr.indeed.com":
        identity += "?" + parsed.query
    job_id = hashlib.sha256(identity.encode()).hexdigest()[:20]
    match = ROLE_WORDS.search(title)
    job = dict(id=job_id, role=role, title=title, location="Türkiye", source=source, url=url,
               position=match[0] if match else POSITIONS[role], **publication(row))
    snippet = postings.text(row.get("snippet"), 420)
    parse_place(job, title, unquote(parsed.path).replace("/", " "), snippet)
    company = postings.text(row.get("company_name")) or employer_from_title(title)
    if company:
        job["company"] = company
    if snippet:
        job["excerpt"] = snippet
    extract_description(job, row, snippet)
    return job


class FeedError(Exception):
    """Safe to show in a log. Never include a request URL or the raw response."""


def search(query, key):
    # The dedicated Google Jobs engine rejects country tr. Search Turkish
    # listing URLs in Google's last-month index via the regular Search API.
    terms = f'"{query}"'
    if query == "Acil Servis Hekimi":
        terms = f'({terms} OR "Acil Hekimi")'
    params = urlencode(dict(engine="google", q=f"{terms} ({SITES})", gl="tr",
                            hl="tr", tbs="qdr:m", api_key=key))
    try:
        with urlopen("https://serpapi.com/search.json?" + params, timeout=25) as response:
            data = json.load(response)
    except HTTPError as exc:
        reason = ""
        if exc.code == 400:
            try:
                message = json.loads(exc.read(16384)).get("error", "").lower()
            except (AttributeError, OSError, ValueError):
                message = ""
            # Map provider messages to fixed labels to avoid logging request data.
            for term in ("api key", "api_key", "location", "country", "language",
                         "unsupported", "not supported", "missing", "engine", "query"):
                if term in message:
                    reason = f" ({term})"
                    break
        raise FeedError(f"SerpApi HTTP {exc.code}{reason}") from None
    except (OSError, ValueError):
        raise FeedError("SerpApi connection or JSON error") from None

    if not isinstance(data, dict):
        raise FeedError("Invalid SerpApi response")
    if str(data.get("error", "")).startswith("Google hasn't returned any results"):
        return []
    rows = data.get("organic_results")
    if data.get("error") or not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise FeedError("SerpApi rejected the query or returned unexpected data")
    # Cached results may be older than this request, particularly near midnight.
    reference = datetime.now(ISTANBUL)
    metadata = data.get("search_metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("created_at"), str):
        try:
            stamp = datetime.fromisoformat(metadata["created_at"].replace(" UTC", "+00:00").replace("Z", "+00:00"))
            if stamp.tzinfo:
                reference = stamp.astimezone(ISTANBUL)
        except (ValueError, OverflowError):
            pass
    for row in rows:
        if any(field in row for field in ("datePosted", "date_posted", "date")):
            row["_retrieved_at"] = reference
    return rows


def snapshot(key, *, include_details=False):
    if not key:
        raise FeedError("Set SERPAPI_KEY to enable the automatic feed")
    jobs = {}
    for query in QUERIES:
        for row in search(query, key):
            job = organic_job(row)
            if job:
                jobs.setdefault(job["id"], job)
    if include_details and jobs:
        for job_id, data in postings.fetch_postings(jobs.values(), JOB_PATHS).items():
            try:
                enriched = jobs[job_id].copy()
                apply_posting(enriched, data)
                jobs[job_id] = enriched
            except (ValueError, TypeError, RecursionError, OverflowError):
                # A malformed optional posting should not break the whole feed.
                continue
    return dict(state="ready", updatedAt=datetime.now(ISTANBUL).isoformat(timespec="seconds"),
                jobs=list(jobs.values()))
