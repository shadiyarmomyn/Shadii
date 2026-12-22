"""Prepare the Pages artifact. Never replace a working feed on a scheduled failure."""
from collections import Counter
import json
import logging
import os

from app import CACHE, refresh
from jobs import FeedError


def build(key, *, allow_manual=False):
    try:
        data = refresh(key)
    except FeedError as error:
        # FeedError contains only a local message or HTTP status, never the API response.
        if not allow_manual:
            print(f"::error::{error}")
            return 1
        print(f"::warning::{error}. Publishing direct search only.")
        CACHE.write_text(json.dumps({"state": "manual", "jobs": [], "updatedAt": None}),
                         encoding="utf-8")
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
    if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("::notice::%(message)s"))
        for name in ("postings", "jobs"):
            logger = logging.getLogger(name)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
    raise SystemExit(build(os.getenv("SERPAPI_KEY", "").strip(),
                           allow_manual=os.getenv("ALLOW_MANUAL") == "true"))
