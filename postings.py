"""Optional public JobPosting metadata for the individual URLs selected in jobs.py."""
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

AGENT = "HekimBul/1.0 (+https://github.com/shadiyarmomyn/Shadii)"
MAX_BYTES = 2_000_000


class SchemaScripts(HTMLParser):
    """Read schema data only. Do not take site-wide contact details or execute scripts."""

    def __init__(self):
        super().__init__()
        self.collect = False
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            mime = (dict(attrs).get("type") or "").split(";")[0].strip().lower()
            self.collect = mime == "application/ld+json"

    def handle_data(self, data):
        if self.collect:
            self.blocks.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.collect = False


def values(obj):
    if obj is None:
        return []
    return obj if isinstance(obj, list) else [obj]


def schema_job(html):
    parser = SchemaScripts()
    parser.feed(html)
    parser.close()
    listings = []
    for block in parser.blocks:
        try:
            pending = values(json.loads(block.strip().rstrip(";")))
        except (ValueError, RecursionError):
            continue
        while pending:
            obj = pending.pop()
            if not isinstance(obj, dict):
                continue
            if any(str(t).split("/")[-1] == "JobPosting" for t in values(obj.get("@type"))):
                listings.append(obj)
            else:
                for name in ("@graph", "mainEntity"):
                    pending.extend(values(obj.get(name)))
    # A list of related openings is not a reliable description of this vacancy.
    return listings[0] if len(listings) == 1 else None


def text(value, limit=160):
    if not isinstance(value, str):
        return ""
    plain = re.sub(r"<[^>]*>", " ", unescape(value))
    plain = " ".join(plain.split())
    if len(plain) <= limit:
        return plain
    return plain[:limit].rsplit(" ", 1)[0].rstrip(".,; ") + "…"


def phone(number):
    if not isinstance(number, str) or not re.fullmatch(r"[+()\d .-]+", number):
        return ""
    digits = re.sub(r"\D", "", number)
    match = re.fullmatch(r"(?:(?:00)?90|0)?([23458][0-9]{9})", digits)
    return "+90" + match[1] if match else ""


def email(address):
    if not isinstance(address, str):
        return ""
    address = address.removeprefix("mailto:").strip()
    if re.fullmatch(r"[a-zA-Z0-9._+-]{1,64}@[a-zA-Z0-9.-]{1,180}\.[a-zA-Z]{2,24}", address):
        return address
    return ""


def hr_link(value):
    if not isinstance(value, str) or not value.startswith("https://"):
        return ""
    try:
        host = urlsplit(value).netloc
    except ValueError:
        return ""
    if not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,24}", host) or re.search(r"[\s\\]", value):
        return ""
    return value


def contacts(post, description):
    """Use only explicit application contacts, never generic support or personal profiles."""
    result = {}
    for contact in values(post.get("applicationContact")):
        if not isinstance(contact, dict):
            continue
        for field, value in (("email", email(contact.get("email"))),
                             ("phone", phone(contact.get("telephone"))),
                             ("hrUrl", hr_link(contact.get("url")))):
            if value:
                result.setdefault(field, value)
    # Some boards put application instructions in the listing body.
    for match in re.finditer(r"\b(?:iletişim|başvuru(?: için)?|insan kaynakları|İK|HR|CV için)"
                             r"\s*(?:tel(?:efon)?|e-?posta|mail|linki)?\s*[:\-]\s*([^;]{1,160})",
                             description, re.I):
        line = match[1]
        address = re.search(r"[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,24}", line, re.I)
        number = re.search(r"(?:\+?90\s*|0)?\(?[23458]\d{2}\)?[ .-]*\d{3}[ .-]*\d{2}[ .-]*\d{2}(?!\d)", line)
        url = re.match(r"https://[^\s<>]+", line)
        if address and email(address[0]):
            result.setdefault("email", email(address[0]))
        if number and phone(number[0]):
            result.setdefault("phone", phone(number[0]))
        if url and hr_link(url[0]):
            result.setdefault("hrUrl", url[0].rstrip(".,;"))
    return result


def requirements(post, description):
    parts = []
    for field in ("qualifications", "experienceRequirements", "educationRequirements", "skills"):
        for item in values(post.get(field)):
            if isinstance(item, dict):
                item = item.get("name") or item.get("description") or item.get("credentialCategory")
            entry = text(item, 350)
            if entry and entry not in parts:
                parts.append(entry)
    if parts:
        return text(" · ".join(parts), 550)
    match = re.search(r"(?:aranan (?:nitelikler|özellikler)|genel nitelikler|aday kriterleri|requirements)"
                      r"\s*[:\-]?\s*(.+)", description, re.I)
    if match:
        section = re.split(r"(?:iş tanımı|iletişim|başvuru|firma hakkında|sunduğumuz)", match[1], flags=re.I)[0]
        return text(section, 450)
    return ""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_public(opener, url, limit):
    request = Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
    with opener.open(request, timeout=5) as response:
        return response.read(limit).decode("utf-8", errors="replace")


def policy_for(opener, host):
    rules = RobotFileParser()
    try:
        body = read_public(opener, f"https://{host}/robots.txt", 512_000)
        if not body or body.lstrip().startswith("<"):
            return None
        rules.parse(body.splitlines())
    except HTTPError as exc:
        if exc.code != 404:
            return None
        rules.allow_all = True
    return rules


def fetch_postings(jobs, paths):
    """Bound the optional work and process listings sequentially per host."""
    groups = {}
    for job in jobs:
        parsed = urlsplit(job["url"])
        prefix = paths.get(parsed.netloc.removeprefix("www."))
        if (parsed.scheme == "https" and prefix and parsed.path.startswith(prefix)
                and ".." not in parsed.path and "\\" not in parsed.path):
            groups.setdefault(parsed.netloc, []).append(job)
    deadline = time.monotonic() + 45

    def fetch_board(pair):
        host, entries = pair
        opener = build_opener(NoRedirect())
        results = {}
        pages = 0
        outcome = "complete"
        try:
            rules = policy_for(opener, host)
            if rules is None:
                outcome = "robots.txt unavailable"
                return results
            wait = max(1, rules.crawl_delay(AGENT) or 0)
            for job in entries:
                if time.monotonic() + wait > deadline:
                    outcome = "time budget reached"
                    break
                if not rules.can_fetch(AGENT, job["url"]):
                    outcome = "restricted by robots.txt"
                    continue
                time.sleep(wait)
                try:
                    page = read_public(opener, job["url"], MAX_BYTES)
                    pages += 1
                    data = schema_job(page)
                    if data:
                        results[job["id"]] = data
                except HTTPError as exc:
                    outcome = f"HTTP {exc.code}"
                    if exc.code in (401, 403, 429):
                        break
                except (ValueError, AssertionError, RecursionError):
                    continue
        except (OSError, HTTPException, ValueError) as error:
            outcome = type(error).__name__
        finally:
            logging.getLogger(__name__).info("%s: %d JobPosting records from %d pages (%s)",
                                             host, len(results), pages, outcome)
        return results

    postings = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(fetch_board, groups.items()):
            postings.update(result)
    return postings
