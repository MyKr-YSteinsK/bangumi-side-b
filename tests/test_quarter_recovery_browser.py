"""Quarter interaction with a slow or unavailable versioned details file."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from tests.test_entry_recovery_browser import _route
from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]
QUARTER = "**/data/quarters/2026-07.json*"
CARD = '[data-subject-id="101"] [data-open-subject]'


def _open(page: Page, site: str, fragment: str = "") -> list[Route]:
    requests: list[Route] = []
    page.route(QUARTER, lambda route: requests.append(route))
    with page.expect_request(QUARTER):
        page.goto(f"{site}/2026-07/index.html{fragment}", wait_until="domcontentloaded")
    first = _route(page, requests, 0)
    assert re.search(r"2026-07\.json\?v=[0-9a-f]+$", first.request.url)
    return requests


@pytest.mark.parametrize("width", [393, 1280])
def test_search_and_read_before_quarter_arrival(
    motion_page: Page, site_server: str, width: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": 852})
    page.emulate_media(color_scheme="dark", reduced_motion="reduce")
    requests = _open(page, site_server)
    card = page.locator(CARD)
    card.evaluate("el => { window.card = el; }")
    search = page.locator("[data-search]")
    search.fill("中文 101")
    page.set_viewport_size({"width": width - 12, "height": 814})
    expect(card).to_be_visible(timeout=1400)
    expect(page.locator("[data-no-results]")).to_be_hidden()
    expect(page.locator(".subject-row:visible")).to_have_count(1)
    expect(page.locator("[data-results-summary]")).to_contain_text("正在读取")
    page.get_by_role("button", name="列表视图").click()
    base = page.url
    card.press("Enter")
    detail = page.locator("[data-detail-panel]")
    expect(detail).to_contain_text("正在读取季度详情", timeout=1400)
    expect(detail).to_contain_text("中文 101")
    expect(page).to_have_url(base + "#bgm-101")
    history = page.evaluate("history.length")
    back = detail.locator("[data-detail-close]")
    back.evaluate("el => { window.backButton = el; }")
    requests[0].continue_()
    expect(detail.locator("h2")).to_have_text("中文 101")
    assert back.evaluate("el => el === window.backButton")
    if width < 768:
        expect(back).to_be_focused()
    assert page.evaluate("history.length") == history
    back.click()
    expect(page).to_have_url(base)
    expect(card).to_be_focused()
    expect(search).to_have_value("中文 101")
    expect(page.locator(".subject-row:visible")).to_have_count(1)
    expect(page.get_by_role("button", name="列表视图")).to_have_attribute(
        "aria-pressed", "true"
    )
    assert card.evaluate("el => el === window.card")
    assert len(requests) == 1


@pytest.mark.parametrize("exit_first", [False, True])
def test_failed_direct_link_retries_or_discards_late_detail(
    motion_page: Page, site_server: str, exit_first: bool,
) -> None:
    page = motion_page
    requests = _open(page, site_server, "#bgm-101")
    detail = page.locator("[data-detail-panel]")
    expect(detail).to_contain_text("正在读取季度详情", timeout=1600)
    original = page.url
    length = page.evaluate("history.length")
    requests[0].fulfill(status=503)
    retry = detail.get_by_role("button", name="重新加载")
    expect(retry).to_be_visible()
    with page.expect_request(QUARTER):
        retry.press("Enter")
    expect(detail.locator("[data-detail-close]")).to_be_focused()
    if exit_first:
        page.keyboard.press("Escape")
        expect(page.locator(CARD)).to_be_focused()
        expect(page).to_have_url(original.split("#")[0])
    _route(page, requests, 1).continue_()
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    if exit_first:
        expect(detail).to_be_hidden()
        expect(page.locator(CARD)).to_be_focused()
        expect(page).to_have_url(original.split("#")[0])
    else:
        expect(detail.locator(".detail-hero h2")).to_have_text("中文 101")
        expect(page).to_have_url(original)
    assert page.evaluate("history.length") == length
    assert len(requests) == 2
    assert requests[0].request.url == requests[1].request.url


@pytest.mark.parametrize(
    "fault", ["wrong", "malformed", "missing", "extra", "duplicate"]
)
def test_page_retry_preserves_static_browsing_and_current_choice(
    motion_page: Page, site_server: str, mobile_site: Path, fault: str,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": 360, "height": 800})
    requests = _open(page, site_server)
    payload = json.loads(
        (mobile_site / "data/quarters/2026-07.json").read_text(encoding="utf-8")
    )
    if fault == "wrong":
        requests[0].fulfill(json={**payload, "quarter": "2026-04"})
    elif fault == "missing":
        payload["tv"]["continuing"] = []
        requests[0].fulfill(json=payload)
    elif fault in ("extra", "duplicate"):
        records = payload["tv"]["premiere"]
        if fault == "extra":
            records.append({**records[0], "subject_id": 90001})
        else:
            records[1] = records[0]
        requests[0].fulfill(json=payload)
    else:
        requests[0].fulfill(body="{bad json")
    retry = page.locator("[data-quarter-retry]")
    expect(retry).to_be_visible(timeout=1500)
    expect(page.locator("[data-no-results]")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    search = page.locator("[data-search]")
    search.fill("中文 101")
    card = page.locator(CARD)
    expect(card).to_be_visible()
    expect(page.locator(".subject-row:visible")).to_have_count(1)
    with page.expect_request(QUARTER):
        retry.evaluate("el => { el.click(); el.click(); }")
    expect(retry).to_be_hidden()
    card.click()
    detail = page.locator("[data-detail-panel]")
    expect(detail).to_contain_text("正在读取季度详情")
    page.keyboard.press("Escape")
    expect(page.locator(CARD)).to_be_focused()
    page.locator('[data-media-mode="movie"]').click()
    search.fill("202")
    page.locator('[data-subject-id="202"] [data-open-subject]').click()
    expect(detail).to_contain_text("中文 202")
    _route(page, requests, 1).continue_()
    expect(detail.locator(".detail-hero h2")).to_have_text("中文 202")
    assert page.url.endswith("#bgm-202")
    assert len(requests) == 2
    assert requests[0].request.url == requests[1].request.url


def test_saved_list_can_switch_to_grid_and_edit_draft_while_waiting(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    requests = _open(page, site_server)
    grid = page.get_by_role("button", name="网格视图")
    rows = page.locator('[data-list-section="tv"] .result-list')
    columns = "el => getComputedStyle(el).gridTemplateColumns.split(' ').length"
    assert rows.evaluate(columns) == 1
    grid.click()
    expect(grid).to_have_attribute("aria-pressed", "true")
    assert rows.evaluate(columns) == 2
    page.locator("[data-filter-toggle]").click()
    continuing = page.get_by_label("续播")
    continuing.check()
    continuing.focus()
    requests[0].continue_()
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    expect(continuing).to_be_focused()
    expect(continuing).to_be_checked()
    page.locator(".filter-apply-mobile").click()
    expect(page.locator(".subject-row:visible")).to_have_count(1)
    expect(page.locator(CARD)).to_be_visible()
    assert rows.evaluate(columns) == 2
