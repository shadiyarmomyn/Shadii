"""Fetch a daily, deduplicated snapshot of Turkish physician vacancies."""
from collections import Counter
import hashlib
import json
import logging
import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

import postings
from places import PROVINCES, normalize, parse_place

WEB = Path(__file__).resolve().parent / "web"
ISTANBUL = timezone(timedelta(hours=3), "Europe/Istanbul")
# Reserve space in Google's first page for smaller boards and direct recruitment.
# Three searches per refresh, independent of the number of visitors.
TERMS = ('("Pratisyen Hekim" OR "Ambulans Hekimi" OR "Acil Servis Hekimi" '
         'OR "Acil Hekimi" OR "Pratisyen Doktor" OR "Ambulans Doktoru")')
QUERIES = (
    TERMS + " (site:kariyer.net/is-ilani/ OR site:yenibiris.com/is-ilani/)",
    TERMS + " (site:isinolsun.com/is-ilani/ OR site:tipilan.com OR site:eleman.net/is-ilani/ "
    "OR site:secretcv.com OR site:tr.linkedin.com/jobs/view/ OR site:tr.indeed.com/viewjob "
    "OR site:elemanonline.com.tr OR site:isbul.net OR site:tr.jooble.org/jdp/)",
    TERMS + ' ("aranıyor" OR "arıyoruz" OR "alınacaktır" OR "iş ilanı") '
    '-site:kariyer.net -site:yenibiris.com -inurl:is-ilanlari',
)
# Only these exact sources and paths may receive server-side JobPosting requests.
JOB_PATHS = {
    "kariyer.net": "/is-ilani/", "eleman.net": "/is-ilani/", "yenibiris.com": "/is-ilani/",
    "tr.linkedin.com": "/jobs/view/", "linkedin.com": "/jobs/view/", "tr.indeed.com": "/viewjob",
    "isinolsun.com": "/is-ilani/", "isbul.net": "/is-ilani/", "tr.jooble.org": "/jdp/",
    "jobs.smartrecruiters.com": "/", "jobs.lever.co": "/", "jobs.ashbyhq.com": "/",
}
BOARD_PAGES = {
    "secretcv.com": r"/[^/]+/[^/]+-is-ilan(?:lari|i)-\d+/?",
    "elemanonline.com.tr": r"/[^/]+-i\d+(?:\.html)?/?",
    "tipilan.com": r"/(?:ilan(?:-detay)?/[^/]+|[^/]*(?:hekim|doktor|tabip)[^/]*)/?",
    "sahibinden.com": r"/ilan/is-ilanlari-[^/]+-\d{6,}/detay/?",
    "iskurisilanlari.com": r"/[^/]*(?:hekim|doktor|tabip)[^/]+/?",
}
SOCIAL_PAGES = {
    "instagram.com": r"/(?:[^/]+/)?(?:p|reel)/[\w-]+/?",
    "facebook.com": r"/(?:groups/)?[^/]+/posts/[\w-]+/?",
    "linkedin.com": r"/posts/[^/]+/?", "tr.linkedin.com": r"/posts/[^/]+/?",
    "x.com": r"/[\w]+/status/\d+/?",
}
HIRING = re.compile(
    r"\b(?:araniyor|aramaktayiz|ariyoruz|alinacaktir|alimi|alinacak|basvurular|istihdam edilecektir|"
    r"ihtiyacimiz (?:vardir|var)|ekibimize katil|basvuru icin|is ilani)\b")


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


POSITIONS = {
    "general": "Pratisyen Hekim",
    "ambulance": "Ambulans Hekimi",
    "emergency": "Acil Servis Hekimi",
}
ROLE_WORDS = re.compile(
    r"\b(?:gece\s+(?:staff\s+)?)?(pratisyen|ambulans|acil)(?:\s+servis)?\s+"
    r"(?:hekim|doktor|tabip|tabib)\w*\b(?:\s*\(\s*(?:acil hekim\w*|gece|gündüz|nöbetçi)\s*\))?", re.I)
EMPLOYER = re.compile(
    r"\b(?:hastane\w*|klini[kğ]\w*|sağlık|tıp merkezi|medical|medikal|üniversitesi|"
    r"hospital|poliklinik\w*|ambulans|hizmetleri|OSGB|A\.?Ş\.?|Ltd|grubu|vakfı)\b", re.I)


def classify(title):
    words = normalize(title)
    if not re.search(r"\b(?:hekim|doktor|tabip|tabib)\w*\b", words):
        return None
    if re.search(r"\b(?:dis hekim|veteriner|hemsire|paramedik|sofor|teknisyen|asistan|att)\w*\b", words):
        return None
    # An employer such as "Özel Ambulans Servisi" can advertise a generalist.
    role = ROLE_WORDS.search(words)
    if role:
        return {"ambulans": "ambulance", "pratisyen": "general", "acil": "emergency"}[role[1]]
    for term, category in (("ambulans", "ambulance"), ("acil", "emergency"), ("pratisyen", "general")):
        if term in words.split():
            return category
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


def employer_from_title(title, slug):
    match = re.match(r"(.{2,100}?)\s+şirketi\s+.+?konumunda\s+", title, re.I)
    if match:
        return match[1].strip()
    role = ROLE_WORDS.search(title)
    if not role:
        return ""
    before = title[:role.start()].strip(" -|–·,")
    after = re.split(r"\s+[-|–·]\s+", title[role.end():])
    # Boards may use either "company position" or "position company".
    # Check short brand names against the start of the actual listing URL.
    path = normalize(slug)
    for part in [before, *after]:
        part = part.strip(" -|–·,")
        plain = normalize(part)
        if (len(plain) < 3 or len(part) > 105 or plain in PROVINCES
                or re.search(r"\biş ilan|aranıyor|konumunda|kariyer\.net|eleman\.net", part, re.I)):
            continue
        truncated = part.endswith(("...", "…"))
        if (EMPLOYER.search(part) or path.startswith(plain + " " + normalize(role[0]))
                or (truncated and len(plain) > 8 and path.startswith(plain + " "))):
            return re.sub(r"\s*\.{3}$", "…", part)
    return ""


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
                parse_place(job, region, locality, address=True)
                break
        elif isinstance(address, str):
            parse_place(job, address, address=True)
            break
    job.update(publication({"datePosted": data.get("datePosted")}))
    extract_description(job, data, postings.text(data.get("description"), 6000))
    job["detailsSource"] = "listing"


def listing_path(source, parsed, title, snippet):
    """Return a listing identity and type, excluding search pages and employment guides."""
    path = parsed.path
    prefix = JOB_PATHS.get(source)
    if not path.strip("/") or ".." in unquote(path) or "\\" in unquote(path):
        return None
    if source == "esube.iskur.gov.tr":
        match = re.search(r"(?:^|&)uiID=(\d{6,15})(?:&|$)", parsed.query, re.I)
        if match and path.lower() == "/istihdam/acikisilandetay.aspx":
            return path.lower() + "?uiID=" + match[1], "board"
        return None
    if source == "tipilan.com" and re.search(r"\b(?:ilanlari|ilanlar|kategori|etiket|arama)\b",
                                            normalize(unquote(path))):
        return None
    if source == "tr.indeed.com":
        match = re.search(r"(?:^|&)jk=([a-zA-Z0-9]+)(?:&|$)", parsed.query)
        return (path + "?jk=" + match[1], "board") if match and path == prefix else None
    if prefix and path.startswith(prefix) and path[len(prefix):].strip("/"):
        if prefix == "/" and path.strip("/").count("/") < 1:
            return None
        return path, "board"
    if source in BOARD_PAGES and re.fullmatch(BOARD_PAGES[source], path, re.I):
        return path, "board"
    # Beyond the board allowlist, require a real call for applicants. These
    # public results are links only. Never request their URLs from the server.
    if not HIRING.search(normalize(title + " " + snippet)):
        return None
    if source in SOCIAL_PAGES and re.fullmatch(SOCIAL_PAGES[source], path):
        return path, "social"
    if source in JOB_PATHS or source in SOCIAL_PAGES or source in BOARD_PAGES:
        return None
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:com\.tr|org\.tr|edu\.tr|gov\.tr|tr|com|org)", source):
        return None
    slug = normalize(unquote(path))
    if re.search(r"\b(?:is ilanlari|ilanlar|kategori|etiket|category|tag|arama|search|maaslari|nedir)\b",
                 normalize(title) + " " + slug):
        return None
    role_in_title = ROLE_WORDS.search(normalize(title))
    clinic = re.search(r"(?:hastane|tipmerkezi|klinik)", source)
    if ROLE_WORDS.search(slug) and (HIRING.search(normalize(title)) or (clinic and role_in_title)):
        return path, "web"
    careers_page = re.search(r"\b(?:ilan|is ilani|jobs|kariyer|career|careers|basvuru|duyuru)\b", slug)
    if careers_page and role_in_title and len(slug.split()) > 1:
        return path, "web"
    return None


def organic_job(row):
    """Convert an individual public listing to a card."""
    title = postings.text(row.get("title"), 230)
    snippet = postings.text(row.get("snippet"), 420)
    url = row.get("link")
    if not safe_url(url):
        return None
    parsed = urlsplit(url)
    source = parsed.hostname.removeprefix("www.")
    if parsed.netloc != parsed.hostname:
        return None
    listing = listing_path(source, parsed, title, snippet)
    if not listing:
        return None
    path, channel = listing
    role = classify(title)
    if not role:
        # A board may use a generic page heading or just “Doktor”. Accept
        # an explicit physician title from the excerpt in those cases only.
        heading = normalize(title)
        generic = (heading.startswith(("acik is ilan detay", "acik is ilani detay"))
                   or re.match(r"^(?:doktor|hekim|tabip)(?: is ilani|$)", heading))
        if (channel == "social" or (channel == "board" and generic)) and not re.search(
                r"\b(?:hemsire|sofor|paramedik|teknisyen|asistan|veteriner|dis hekim)\w*", heading):
            if ROLE_WORDS.search(normalize(snippet)):
                role = classify(snippet)
    if not role:
        return None
    identity = source + path.rstrip("/")
    job_id = hashlib.sha256(identity.encode()).hexdigest()[:20]
    match = ROLE_WORDS.search(title)
    position = re.sub(r"\(\s+", "(", match[0]) if match else POSITIONS[role]
    job = dict(id=job_id, role=role, title=title, location="Türkiye", source=source, url=url,
               position=position, **publication(row))
    job["channel"] = channel
    slug = unquote(parsed.path.removeprefix(JOB_PATHS.get(source, "/")))
    parse_place(job, title, slug, snippet)
    company = postings.text(row.get("company_name")) or employer_from_title(title, slug)
    if company:
        job["company"] = company
    if snippet:
        job["excerpt"] = snippet
    printed_date = re.search(r"iş ilanı\s*[-–]\s*(\d{2}\.\d{2}\.\d{4})\b", title, re.I)
    if printed_date and job.get("dateKind") != "posted":
        job.update(publication({"datePosted": printed_date[1]}))
    extract_description(job, row, snippet)
    return job


class FeedError(Exception):
    """Safe to show in a log. Never include a request URL or the raw response."""


def search(query, key):
    # The dedicated Google Jobs engine rejects country tr. Search Turkish
    # listing URLs in Google's last-month index via the regular Search API.
    params = urlencode(dict(engine="google", q=query, gl="tr",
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
    for number, query in enumerate(QUERIES, 1):
        rows = search(query, key)
        counts = Counter()
        for row in rows:
            job = organic_job(row)
            if job:
                jobs.setdefault(job["id"], job)
            if safe_url(row.get("link")):
                domain = urlsplit(row["link"]).hostname.removeprefix("www.")
                if re.fullmatch(r"[a-z0-9.-]{1,80}", domain):
                    counts[domain] += 1
        logging.getLogger(__name__).info("Search group %s returned %s organic results from %s", number,
                                         len(rows), ", ".join(f"{k} ({v})" for k, v in counts.most_common()))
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
