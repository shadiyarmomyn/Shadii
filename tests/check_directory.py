"""Report broken board links on manual releases without interrupting daily refreshes."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(url):
    host = urlsplit(url).hostname
    try:
        with urlopen(Request(url, method="HEAD"), timeout=8) as response:
            return f"::notice::{host} HTTP {response.status}"
    except HTTPError as exc:
        return f"::warning::{host} HEAD returned HTTP {exc.code}"
    except (OSError, HTTPException) as exc:
        return f"::warning::{host} could not be verified ({type(getattr(exc, 'reason', exc)).__name__})"


if __name__ == "__main__":
    page = (Path(__file__).resolve().parents[1] / "web/index.html").read_text(encoding="utf-8")
    directory = page.split('id="sites-section"', 1)[1].split("</section>", 1)[0]
    links = re.findall(r'<a href="(https://[^"]+)"', directory)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for report in pool.map(check, links):
            print(report)
