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
    expect(directory.locator("a").filter(has_text="Tıp İlanları")).to_have_attribute("href", "https://tipilan.com/")
    for name in ("Kariyer.net", "İşin Olsun", "Tıp İlanları"):
        site = directory.locator("a").filter(has_text=name)
        expect(site).to_be_visible()
        assert site.get_attribute("href").startswith("https://")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # Fresh, older and undated listings across boards. Preserve date order on ties.
    feed["jobs"] = [
        dict(first, source="kariyer.net", publishedAt="2026-01-09", position="Pratisyen Hekim",
             company="Örnek Hastanesi", district="Çiğli", requirements="Tıp diploması",
             email="hr@example.org", phone="+903120000000", hrUrl="https://example.org/hr",
             validThrough="2026-02-06"),
        dict(second, source="tr.linkedin.com", company="Örnek Sağlık", publishedAt="2026-02-10"),
        dict(first, id="3", source="eleman.net", location="Türkiye", url="https://example.org/3",
             validThrough="2026-01-20", title="Acil Servis Hekimi", role="emergency",
             excerpt="<b>example</b>", hrUrl="javascript:alert(1)", phone="123", email="bad"),
    ]
    page.reload()
    page.click("#home")
    expect(links).to_have_count(3)

    def check_order(sort, expected):
        page.select_option("#sort", sort)
        assert links.evaluate_all("links => links.map(l => l.href.split('/').pop())") == list(expected)

    check_order("newest", "213")
    check_order("oldest", "123")
    check_order("site", "312")
    check_order("city", "213")
    check_order("deadline", "312")
    expect(cards.first.locator(".published")).to_contain_text("не указана")
    cards.first.locator(".more-info").click()
    expect(cards.first.locator(".contacts, .excerpt b")).to_have_count(0)
    expect(cards.first.locator(".excerpt")).to_have_text("<b>example</b>")
    page.fill("#query", "cigli")
    expect(cards).to_have_count(1)
    expect(cards.locator(".company")).to_have_text("Örnek Hastanesi")
    expect(cards.locator(".location")).to_contain_text("Çiğli")
    expect(cards.locator(".deadline")).to_contain_text("6 февр.")
    cards.locator(".more-info").click()
    expect(cards.locator(".requirements")).to_have_text("Tıp diploması")
    expect(cards.locator(".contacts a")).to_have_count(3)
    for target in ("mailto:hr@example.org", "tel:+903120000000", "https://example.org/hr"):
        expect(cards.locator(f'.contacts a[href="{target}"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.fill("#query", "ornek")
    expect(cards).to_have_count(2)
    page.select_option("#source", "tr.linkedin.com")
    expect(cards).to_have_count(1)
    cards.locator(".more-info").click()
    expect(cards.locator(".find-hr")).to_be_visible()
    open_job(second)
    page.check("#unseen")
    expect(cards).to_have_count(0)
    page.click("#reset")
    expect(cards).to_have_count(3)
    page.click("#history")
    expect(links).to_have_count(1)
    page.click("#favorites")
    expect(cards.locator(".company")).to_have_text("Örnek Hastanesi")
    assert not errors, errors
    context.close()
    print(f"Card details, sorting, filters, history, dates, bookmarks and sites passed at {width}px")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which("chromium"))
        for width in (390, 1360):
            check(browser, width)
        browser.close()
