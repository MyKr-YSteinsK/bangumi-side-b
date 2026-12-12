"""Recovery at the site entrance and across online Archive scopes."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, Route, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

INDEX = "**/data/archive-index.json"
CATALOG = "**/data/catalog/2026.json"
RETRY = "[data-archive-retry]"


@pytest.fixture
def page(motion_browser: Browser, site_server: str) -> Iterator[Page]:
    context = motion_browser.new_context(
        viewport={"width": 393, "height": 852}, has_touch=True,
        service_workers="block", color_scheme="dark", reduced_motion="reduce",
    )
    tab = context.new_page()
    tab.set_default_timeout(6500)
    errors: list[str] = []
    tab.on("pageerror", lambda exc: errors.append(str(exc)))
    external: list[str] = []

    def loopback(route: Route) -> None:
        if route.request.url.startswith(site_server + "/"):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    tab.route("**/*", loopback)
    try:
        yield tab
    finally:
        context.close()
    assert not external and not errors


def _route(page: Page, requests: list[Route], i: int) -> Route:
    # The request event can precede dispatch to the route handler.
    deadline = time.monotonic() + 4
    while len(requests) <= i and time.monotonic() < deadline:
        page.wait_for_timeout(10)
    return requests[i]


def _hold(page: Page, pattern: str, url: str) -> list[Route]:
    pending: list[Route] = []
    page.route(pattern, lambda route: pending.append(route))
    with page.expect_request(pattern):
        page.goto(url, wait_until="domcontentloaded")
    _route(page, pending, 0)
    return pending


def _reachable(page: Page, selector: str) -> None:
    button = page.locator(selector)
    expect(button).to_be_visible(timeout=1600)
    button.scroll_into_view_if_needed()
    assert button.evaluate("""el => {
      const r = el.getBoundingClientRect();
      return !el.closest('[inert]') && Math.min(r.width, r.height) >= 44
        && el.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2))
        && document.documentElement.scrollWidth <= innerWidth;
    }""")


@pytest.mark.parametrize("width", [360, 1280])
def test_root_wait_and_retry_lead_to_latest_without_adding_history(
    page: Page, site_server: str, width: int,
) -> None:
    page.set_viewport_size({"width": width, "height": 820})
    if width > 768:
        page.emulate_media(color_scheme="light")
    requests = _hold(page, INDEX, f"{site_server}/index.html")
    for link in ["archive", "settings"]:
        _reachable(page, f'main a[href="{link}/index.html"]')
    length = page.evaluate("history.length")
    requests[0].fulfill(status=503)
    retry = page.locator("[data-root-retry]")
    _reachable(page, "[data-root-retry]")
    with page.expect_request(INDEX):
        retry.press("Enter")
    retry.evaluate("node => node.click()")
    expect(page.locator("main")).to_contain_text("正在打开")
    requests[1].continue_()
    expect(page).to_have_url(f"{site_server}/2026-07/index.html")
    assert len(requests) == 2 and page.evaluate("history.length") == length


@pytest.mark.parametrize("case", ["empty", "missing", "malformed", "invalid"])
def test_root_uses_only_listed_quarters(
    page: Page, mobile_site: Path, site_server: str, case: str,
) -> None:
    payload = json.loads((mobile_site / "data/archive-index.json").read_text("utf-8"))
    requests = _hold(page, INDEX, f"{site_server}/index.html")
    if case == "empty":
        requests[0].fulfill(json={"years": [], "quarters": [], "latest_quarter": None})
    elif case == "malformed":
        requests[0].fulfill(body="{")
    else:
        latest = "2025-01" if case == "missing" else "2026-13"
        requests[0].fulfill(json={**payload, "latest_quarter": latest})
    _reachable(page, "[data-root-retry]")
    expect(page).to_have_url(f"{site_server}/index.html")
    expect(page.locator("h1")).to_contain_text("暂无" if case == "empty" else "无法")
    assert len(requests) == 1


def test_root_link_wins_while_settings_is_still_navigating(
    page: Page, site_server: str,
) -> None:
    indexes = _hold(page, INDEX, f"{site_server}/index.html")
    navigations: list[Route] = []
    page.route("**/settings/index.html", lambda route: navigations.append(route))
    action = 'main a[href="settings/index.html"]'
    _reachable(page, action)
    with page.expect_request("**/settings/index.html"):
        page.locator(action).evaluate("el => el.click()")
    # WebKit can cancel the source document's fetch on navigation.
    # Deliver the stale result while the user's destination is held.
    indexes[0].continue_()
    _route(page, navigations, 0).continue_()
    expect(page).to_have_url(f"{site_server}/settings/index.html")


@pytest.mark.parametrize("failure", ["index", "catalog", "broken", "bad-year"])
@pytest.mark.parametrize("width", [393, 1280])
def test_share_survives_retry(
    page: Page, site_server: str, failure: str, width: int,
) -> None:
    page.set_viewport_size({"width": width, "height": 830})
    if width > 768:
        page.emulate_media(color_scheme="light")
    pattern = INDEX if failure in ("index", "broken") else CATALOG
    scope = "year=2026" if pattern == INDEX else "from=2025&to=2026"
    url = (f"{site_server}/archive/index.html?{scope}&q=101"
           "&occ=2026-07.continuing#bgm-101")
    pending = _hold(page, pattern, url)
    length = page.evaluate("history.length")
    if failure == "broken":
        pending[0].fulfill(json={"years": "2026", "quarters": []})
    elif failure == "bad-year":
        pending[0].fulfill(json={"year": 2025, "records": []})
    else:
        pending[0].fulfill(status=503)
    _reachable(page, RETRY)
    expect(page.locator("[data-no-results]")).to_be_hidden()
    assert page.locator(".master-pane").evaluate("node => node.inert")
    assert page.url == url
    retry = page.locator(RETRY)
    with page.expect_request(pattern):
        retry.press("Enter")
    retry.evaluate("node => node.click()")
    expect(page.locator('[data-scope-choice][aria-selected="true"]')).to_be_focused()
    pending[1].continue_()
    panel = page.locator("[data-detail-panel]")
    expect(panel.locator("h2")).to_have_text("中文 101")
    expect(panel).to_contain_text("续播")
    expect(page.locator("[data-search]")).to_have_value("101")
    expect(page.locator(RETRY)).to_be_hidden()
    assert page.url == url and page.evaluate("history.length") == length
    assert len(pending) == 2
    panel.locator("[data-detail-close]").click()
    expect(page).to_have_url(url.split("&occ=")[0])
    expect(page.locator(".subject-row:visible")).to_have_count(2)


@pytest.mark.parametrize("late_status", [200, 503])
def test_late_retry_cannot_reopen_catalog_after_switching_to_local(
    page: Page, site_server: str, late_status: int,
) -> None:
    url = f"{site_server}/archive/index.html?year=2026"
    page.add_init_script("""(() => {
      const request = window.fetch.bind(window);
      let catalogs = 0;
      window.fetch = async (...args) => {
        const response = await request(...args);
        if (!String(args[0]).includes('/catalog/') || ++catalogs !== 2) return response;
        const mark = () => requestAnimationFrame(() => { window.delivered = true; });
        if (response.ok) {
          const read = response.json.bind(response);
          response.json = async () => {
            const result = await read();
            mark();
            return result;
          };
        } else mark();
        return response;
      };
    })()""")
    pending = _hold(page, CATALOG, url)
    pending[0].fulfill(status=503)
    _reachable(page, RETRY)
    with page.expect_request(CATALOG):
        page.locator(RETRY).tap()
    page.locator('[data-scope-choice="local"]').tap()
    local = page.url
    expect(page.locator("[data-local-status]")).to_contain_text("尚无已下载")
    with page.expect_response(CATALOG) as response:
        if late_status == 200:
            pending[1].continue_()
        else:
            pending[1].fulfill(status=late_status)
    assert response.value.status == late_status
    page.wait_for_function("window.delivered === true")
    expect(page.locator(RETRY)).to_be_hidden()
    expect(page.locator(".subject-row")).to_have_count(0)
    assert "local=1" in local and page.url == local
    with page.expect_request(CATALOG):
        page.go_back()
    _route(page, pending, 2).continue_()
    expect(page.locator(".subject-row:visible").first).to_be_visible()
    expect(page).to_have_url(url)
    page.go_forward()
    expect(page).to_have_url(local)
    expect(page.locator("[data-local-status]")).to_contain_text("尚无已下载")
    assert len(pending) == 3


def test_normal_root_replaces_url_and_no_results_are_not_an_error(
    page: Page, site_server: str,
) -> None:
    page.goto(f"{site_server}/index.html", wait_until="commit")
    expect(page).to_have_url(f"{site_server}/2026-07/index.html")
    page.goto(f"{site_server}/archive/index.html?year=2026&q=nonexistent")
    expect(page.locator("[data-no-results]")).to_be_visible()
    expect(page.locator(RETRY)).to_be_hidden()


@pytest.mark.parametrize("tab", ["year", "range", "quarter"])
def test_reselect_failed_scope_respects_last_tab_and_current_url(
    page: Page, site_server: str, tab: str,
) -> None:
    url = f"{site_server}/archive/index.html?year=2026&q=101"
    pending = _hold(page, INDEX, url)
    target = page.locator(f'[data-scope-choice="{tab}"]')
    if tab != "year":
        target.click()
    pending[0].fulfill(status=503)
    _reachable(page, RETRY)
    expect(target).to_have_attribute("aria-selected", "true")
    with page.expect_request(INDEX):
        target.click()
    _route(page, pending, 1).continue_()
    if tab == "year":
        expect(page.locator("[data-search]")).to_have_value("101")
        expect(page.locator(".subject-row:visible")).to_have_count(2)
    elif tab == "range":
        expect(page.locator("[data-archive-from]")).to_have_value("2026")
        expect(page.locator("[data-range-apply]")).to_be_enabled()
    else:
        expect(page.locator(".archive-quarter-grid")).to_be_visible()
        expect(page.locator("[data-archive-browser]")).to_be_hidden()
    assert len(pending) == 2 and page.url == url
    expect(page.locator(RETRY)).to_be_hidden()


def test_failed_year_reselected_without_losing_query_or_creating_history(
    page: Page, site_server: str,
) -> None:
    url = f"{site_server}/archive/index.html?year=2026&q=101"
    pending = _hold(page, CATALOG, url)
    length = page.evaluate("history.length")
    pending[0].fulfill(status=503)
    _reachable(page, RETRY)
    with page.expect_request(CATALOG):
        page.locator('[data-scope-choice="year"]').tap()
    _route(page, pending, 1).continue_()
    expect(page.locator(".subject-row:visible")).to_have_count(2)
    expect(page.locator("[data-search]")).to_have_value("101")
    assert len(pending) == 2
    assert page.url == url and page.evaluate("history.length") == length
