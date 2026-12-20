"""Fetch a daily, deduplicated snapshot of Turkish physician vacancies."""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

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

    # Prefer a province in the title over a mention in the preview.
    words = normalize(f"{title} {unquote(parsed.path)} {row.get('snippet', '')}").split()
    location = next((PROVINCE_NAMES[w] for w in words if w in PROVINCE_NAMES), "Türkiye")
    identity = source + parsed.path.rstrip("/")
    if source == "tr.indeed.com":
        identity += "?" + parsed.query
    job_id = hashlib.sha256(identity.encode()).hexdigest()[:20]
    return dict(id=job_id, role=role, title=title, location=location, source=source, url=url)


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
    return rows


def snapshot(key):
    if not key:
        raise FeedError("Set SERPAPI_KEY to enable the automatic feed")
    jobs = {}
    for query in QUERIES:
        for row in search(query, key):
            job = organic_job(row)
            if job:
                jobs.setdefault(job["id"], job)
    return dict(state="ready", updatedAt=datetime.now(ISTANBUL).isoformat(timespec="seconds"),
                jobs=list(jobs.values()))
