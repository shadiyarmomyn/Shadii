"""Optional browser checks. Start python3 app.py, then run python3 tests/browser_smoke.py.

Requires Playwright for Python and Chromium. All vacancy data and links are mocked.
"""
from datetime import datetime, timezone
from shutil import which

from playwright.sync_api import expect, sync_playwright


def check(browser, width):
    context = browser.new_context(viewport={"width": width, "height": 900}, timezone_id="UTC")
    context.route("https://example.org/**", lambda route: route.fulfill(body="Test vacancy"))
    first = dict(id="1", title="Pratisyen Hekim", role="general", location="İzmir",
                 source="example.org", url="https://example.org/1")
    second = dict(id="2", title="Ambulans Hekimi", role="ambulance", location="Ankara",
                  source="example.org", url="https://example.org/2")
    feed = {
        "state": "ready",
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "jobs": [
            dict(first, publishedAt="2026-02-10T13:25:00Z", dateKind="posted"),
            dict(second, publishedAt="2026-02-09", dateKind="search"),
        ],
    }
    context.route("**/jobs.json", lambda route: route.fulfill(json=feed))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8000/")
    cards = page.locator("#list .card")
    links = cards.locator(".job")

    def open_job(job):
        link = cards.filter(has_text=job["title"]).locator(".job")
        with page.expect_popup() as popup:
            link.click()
        expect(popup.value).to_have_url(job["url"])
        popup.value.close()
        expect(link).to_contain_text("Уже просмотрено")

    # The old bookmark format contained neither publication nor viewing dates.
    page.evaluate("job => localStorage.setItem('hekimbul.saved.v1', JSON.stringify([job]))", first)
    page.reload()
    expect(links).to_have_count(2)
    expect(cards.filter(has_text=first["title"]).locator(".published")).to_contain_text("16:25")
    date_only = cards.filter(has_text=second["title"]).locator(".published")
    expect(date_only).to_contain_text("9")
    expect(date_only).not_to_contain_text("00:00")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    open_job(first)
    page.reload()
    page.click("#favorites")
    expect(links).to_have_count(1)
    expect(links).to_contain_text("Уже просмотрено")
    page.click("#home")
    open_job(second)
    page.click("#history")
    expect(links).to_have_count(2)
    expect(links.first).to_have_attribute("href", second["url"])
    expect(cards.locator(".viewed-at")).to_have_count(2)
    open_job(first)
    expect(links.first).to_have_attribute("href", first["url"])
    expect(links).to_have_count(2)

    # A subsequent refresh may no longer include previously opened jobs.
    feed["jobs"] = []
    page.reload()
    page.click("#history")
    expect(links).to_have_count(2)
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.click("#clear-history")
    expect(links).to_have_count(2)
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#clear-history")
    expect(links).to_have_count(0)
    page.reload()
    page.click("#favorites")
    expect(links).to_have_count(1)
    expect(links).to_contain_text("Открыть вакансию")
    page.click("#sites")
    directory = page.locator("#sites-section")
    expect(directory).to_be_visible()
    for name in ("Kariyer.net", "İşin Olsun", "Tıp İlanları"):
        site = directory.locator("a").filter(has_text=name)
        expect(site).to_be_visible()
        assert site.get_attribute("href").startswith("https://")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    context.close()
    print(f"History, publication dates, bookmarks and sites passed at {width}px")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which("chromium"))
        for width in (390, 1360):
            check(browser, width)
        browser.close()
