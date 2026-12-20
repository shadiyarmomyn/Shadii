"""Fetch a daily, deduplicated snapshot of Turkish physician vacancies."""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

WEB = Path(__file__).resolve().parent / "web"
ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")
QUERIES = ("Pratisyen Hekim", "Ambulans Hekimi", "Acil Servis Hekimi")


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("ı", "i"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


# Keep one JSON array for the filter and offline (file://) browser use.
province_script = (WEB / "provinces.js").read_text(encoding="utf-8").strip()
PROVINCES = json.loads(province_script.removeprefix("const provinces = ").removesuffix(";"))
TURKISH_PLACES = {normalize(p) for p in PROVINCES} | {"turkiye", "turkey"}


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


def extract(row):
    title, company, location = (str(row.get(field) or "").strip()
                                for field in ("title", "company_name", "location"))
    role = classify(title)
    if not role or not TURKISH_PLACES.intersection(normalize(location).split()):
        return None
    links = [item.get("link") for item in row.get("apply_options") or [] if isinstance(item, dict)]
    url = next((link for link in [*links, row.get("share_link")] if safe_url(link)), None)
    if not url:
        return None
    # Provider IDs can differ for the same job returned by multiple queries.
    identity = [normalize(title), normalize(company) if company else url, normalize(location)]
    job_id = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:20]
    return dict(id=job_id, role=role, title=title, company=company, location=location,
                source=urlsplit(url).hostname.removeprefix("www."), url=url)


class FeedError(Exception):
    """Safe to show in a log. Never include a request URL or the raw response."""


def search(query, key):
    # Use Google's country code and a country-qualified query. SerpApi location
    # names are canonical location IDs and can change with provider updates.
    params = urlencode(dict(engine="google_jobs", q=f"{query} Türkiye", gl="tr",
                            hl="tr", api_key=key))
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
    rows = data.get("jobs_results")
    if data.get("error") or not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise FeedError("SerpApi rejected the query or returned unexpected data")
    return rows


def snapshot(key):
    if not key:
        raise FeedError("Set SERPAPI_KEY to enable the automatic feed")
    jobs = {}
    for query in QUERIES:
        for row in search(query, key):
            job = extract(row)
            if job:
                jobs.setdefault(job["id"], job)
    return dict(state="ready", updatedAt=datetime.now(ISTANBUL).isoformat(timespec="seconds"),
                jobs=list(jobs.values()))
