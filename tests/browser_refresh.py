"""Offline Playwright checks for button-only refresh on both hosts. No network or credentials."""
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
PAGES = "https://shadiyarmomyn.github.io/Shadii/"
LOCAL = "http://127.0.0.1:8000/"


def sample(version):
    return dict(state="ready", updatedAt=f"2026-01-01T12:00:0{version}+03:00",
                jobs=[dict(id="job", title="Pratisyen Hekim", role="general", location="İstanbul",
                           company="Hastane " + str(version), url="https://example.org/job", source="example.org")])


def check(browser, base, width):
    ctx = browser.new_context(viewport={"width": width, "height": 880})
    requests, errors = [], []
    version = 0
    fail = False
    token = "github_pat_mock_for_browser_tests"

    def route(request):
        nonlocal version
        req = request.request
        path = urlsplit(req.url).path
        headers = {"Access-Control-Allow-Origin": "*"}
        if req.url.startswith(base):
            assert "authorization" not in req.headers
            filename = path.rsplit("/", 1)[-1] or "index.html"
            if filename == "jobs.json":
                requests.append("read")
                request.fulfill(json=sample(version))
            elif filename == "refresh":
                assert base == LOCAL and req.method == "POST"
                assert req.headers.get("x-hekimbul-refresh") == "1"
                requests.append("search")
                if fail:
                    request.fulfill(status=502, json={"error": "failed"})
                else:
                    version += 1
                    request.fulfill(json=sample(version))
            else:
                request.fulfill(path=WEB / filename)
        elif req.url.startswith("https://api.github.com/repos/shadiyarmomyn/Shadii/actions/"):
            assert base == PAGES and req.headers["authorization"] == "Bearer " + token
            if path.endswith("/workflows/pages.yml/dispatches"):
                assert req.method == "POST" and req.post_data_json == {"ref": "master", "inputs": {"publish_only": False}}
                requests.append("search")
                if fail:
                    request.fulfill(status=403, headers=headers)
                else:
                    version += 1
                    request.fulfill(json={"workflow_run_id": 42}, headers=headers)
            else:
                assert req.method == "GET" and path.endswith("/runs/42")
                request.fulfill(json={"status": "completed", "conclusion": "success"}, headers=headers)
        elif req.url == "https://github.com/shadiyarmomyn/Shadii/actions/workflows/pages.yml":
            request.fulfill(body="Run workflow")
        else:
            request.abort()

    ctx.route("**/*", route)
    page = ctx.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.install()
    page.goto(base)
    refresh = page.locator("#refresh")
    company = page.locator("#list .company")
    expect(company).to_have_text("Hastane 0")
    expect(refresh).to_be_enabled()
    assert page.locator(".heading > *").evaluate_all(
        "els => els.map(e => e.id || e.className)") == ["result-title", "refresh", "sort-box"]
    page.select_option("#sort", "city")
    page.select_option("#city", "İstanbul")
    page.click("#menu")
    page.click("#history")
    expect(refresh).to_be_hidden()
    page.click("#menu")
    page.click("#home")
    page.clock.fast_forward(180000)
    assert requests == ["read"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    refresh.click()
    if base == PAGES:
        expect(page.locator("#github-guide")).to_be_visible()
        assert requests == ["read"]
        page.click("#quick-setup summary")
        page.fill("#github-token", token)
        with page.expect_response("**/dispatches"):
            page.click("#connect-github button")
        expect(refresh).to_be_disabled()
        expect(company).to_have_text("Hastane 0")
        expect(page.locator("#stop-waiting")).to_be_visible()
        page.clock.fast_forward(8500)
        expect(page.locator("#github-token")).to_have_value("")
        assert token not in page.evaluate("JSON.stringify([localStorage, sessionStorage])")
    expect(company).to_have_text("Hastane 1")
    expect(refresh).to_be_enabled()
    expect(page.locator("#sort")).to_have_value("city")
    expect(page.locator("#city")).to_have_value("İstanbul")
    assert requests.count("search") == 1
    fail = True
    refresh.click()
    expect(page.locator("#refresh-feedback.error")).to_be_visible()
    expect(company).to_have_text("Hastane 1")
    expect(refresh).to_be_enabled()
    assert requests.count("search") == 2
    if base == PAGES:
        # The no-token path waits for the owner to run the GitHub workflow.
        refresh.click()
        with page.expect_popup() as popup:
            page.click("#open-actions")
        popup.value.close()
        expect(page.locator("#stop-waiting")).to_be_visible()
        page.clock.fast_forward(8500)
        expect(company).to_have_text("Hastane 1")
        version = 2
        page.clock.fast_forward(8500)
        expect(company).to_have_text("Hastane 2")
        assert requests.count("search") == 2
        refresh.click()
        with page.expect_popup() as popup:
            page.click("#open-actions")
        popup.value.close()
        page.click("#stop-waiting")
        expect(refresh).to_be_enabled()
        expect(company).to_have_text("Hastane 2")
    count = len(requests)
    page.clock.fast_forward(180000)
    assert len(requests) == count
    assert not errors, errors
    ctx.close()
    print(f"Manual refresh passed at {width}px on {base}")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=which("chromium"))
        check(browser, LOCAL, 1360)
        check(browser, PAGES, 390)
        browser.close()
