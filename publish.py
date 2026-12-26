"""Publish a manually requested search or carry forward the published feed as-is."""
import argparse
from collections import Counter
from datetime import datetime
import json
import logging
import os
from urllib.request import urlopen

from app import CACHE, refresh
from jobs import FeedError


def reuse_published():
    """A UI-only release must never spend SerpApi quota or clear the last working list."""
    url = "https://shadiyarmomyn.github.io/Shadii/jobs.json"
    try:
        with urlopen(url, timeout=25) as response:
            content = response.read(2_000_000)
        feed = json.loads(content)
        stamp = datetime.fromisoformat(feed["updatedAt"])
        if stamp.tzinfo is None or feed["state"] != "ready" or not isinstance(feed["jobs"], list):
            raise ValueError("No published feed")
    except (OSError, KeyError, ValueError, TypeError):
        print("::error::Could not read the previous list. Publication stopped without searching.")
        return 1
    CACHE.write_bytes(content)
    print(f"::notice::Reused {len(feed['jobs'])} published vacancies from {stamp.isoformat()}")
    return 0


def build(key):
    try:
        data = refresh(key)
    except FeedError as error:
        print(f"::error::{error}")
        return 1
    else:
        counts = Counter(job["role"] for job in data["jobs"])
        print(f"::notice::Google Search: {len(data['jobs'])} vacancies after filtering "
              f"(general: {counts['general']}, ambulance: {counts['ambulance']}, "
              f"emergency: {counts['emergency']})")
        sources = Counter(job.get("source", "") for job in data["jobs"])
        print("::notice::Sources: " + ", ".join(f"{name} ({n})" for name, n in sources.most_common()))
        dates = Counter(job.get("dateKind", "unknown") for job in data["jobs"])
        print(f"::notice::Listing dates: {dates['posted']} posted, {dates['search']} search, "
              f"{dates['approx']} approximate, {dates['unknown']} unknown")
        totals = [f"{field}={sum(bool(job.get(field)) for job in data['jobs'])}"
                  for field in ("detailsSource", "company", "district", "email", "phone", "hrUrl",
                                "validThrough", "requirements", "excerpt")]
        print("::notice::Available listing details: " + ", ".join(totals))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse", action="store_true", help="Publish the UI with the existing list")
    if parser.parse_args().reuse:
        raise SystemExit(reuse_published())
    if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("::notice::%(message)s"))
        for name in ("postings", "jobs"):
            logger = logging.getLogger(name)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
    raise SystemExit(build(os.getenv("SERPAPI_KEY", "").strip()))
