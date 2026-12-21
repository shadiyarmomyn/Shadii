"""Review the job cards in a manual release. Do not log contacts, query strings or descriptions."""
import json
from pathlib import Path
from urllib.parse import urlsplit


def check(data):
    seen = set()
    for job in data["jobs"]:
        assert job["id"] not in seen
        seen.add(job["id"])
        assert job["position"] and job["title"] and job["source"]
        url = urlsplit(job["url"])
        assert url.scheme == "https" and url.hostname.removeprefix("www.") == job["source"]
    known = sum(job["location"] != "Türkiye" for job in data["jobs"])
    print(f"::notice::Location available for {known} of {len(seen)} listings")


if __name__ == "__main__":
    check(json.loads(Path("web/jobs.json").read_text(encoding="utf-8")))
