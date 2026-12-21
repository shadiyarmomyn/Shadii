"""Review the job cards in a manual release. Do not log contacts, query strings or descriptions."""
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit


def summary(value):
    # The listings are external data. Only show short, single-line labels in CI.
    value = re.sub(r"\S+@\S+|[+\d ()-]{8,}", " ", value)
    return " ".join(re.sub(r"[^\wçığşöüÇİĞŞÖÜ .,()|-]", " ", value).split())[:105]


def check(data):
    seen = set()
    for job in data["jobs"]:
        assert job["id"] not in seen
        seen.add(job["id"])
        assert job["position"] and job["title"] and job["source"]
        url = urlsplit(job["url"])
        assert url.scheme == "https" and url.hostname.removeprefix("www.") == job["source"]
        if not job.get("company") or job["location"] == "Türkiye":
            label = summary(job["title"])
            slug = summary(unquote(url.path.rsplit("/", 1)[-1]))
            print(f"::notice::Incomplete card on {job['source']} ({job['location']}) | {label} | {slug}")


if __name__ == "__main__":
    check(json.loads(Path("web/jobs.json").read_text(encoding="utf-8")))
