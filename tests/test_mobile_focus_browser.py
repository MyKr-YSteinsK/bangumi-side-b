"""Keyboard ownership across the narrow Quarter and Archive workspaces."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture(params=("2026-07", "archive"), ids=("quarter", "archive"))
def browse(
    request: pytest.FixtureRequest, motion_page: Page, site_server: str,
) -> Page:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{site_server}/{request.param}/index.html")
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    return page


def _check_panel(page: Page, kind: str) -> None:
    panel = page.locator(f"[data-{kind}-panel]")
    close = panel.locator(f"[data-{kind}-close]")
    expect(close).to_be_visible()
    expect(close).to_be_focused(timeout=1500)
    page.keyboard.press("Shift+Tab")
    assert panel.evaluate("node => node.contains(document.activeElement)")
    expect(close).not_to_be_focused()
    page.keyboard.press("Tab")
    expect(close).to_be_focused()
    for selector in ("[data-search]", "[data-mobile-menu-toggle]", ".brand"):
        page.locator(selector).evaluate("el => el.focus({preventScroll: true})")
        assert panel.evaluate("node => node.contains(document.activeElement)"), selector


def _open_scrolled_card(page: Page) -> tuple[Locator, int]:
    card = page.locator(".subject-row:visible [data-open-subject]").nth(13)
    card.evaluate("el => el.scrollIntoView({block: 'center'})")
    card.focus()
    offset = page.evaluate("scrollY")
    assert offset > 0
    page.keyboard.press("Enter")
    expect(page.locator("[data-detail-close]")).to_be_focused(timeout=1500)
    return card, offset


def test_escape_dismisses_the_lightbox_before_the_detail(browse: Page) -> None:
    page = browse
    page.locator("[data-search]").fill("101")
    card = page.locator(
        '.subject-row:visible[data-appearance="continuing"] [data-open-subject]'
    )
    list_url = page.url
    card.press("Enter")
    cover = page.locator("[data-detail-panel] [data-lightbox]")
    expect(cover).to_be_visible()
    _check_panel(page, "detail")
    detail_url = page.url
    cover.press("Enter")
    lightbox = page.locator("dialog.cover-lightbox")
    expect(lightbox).to_be_visible()
    page.keyboard.press("Escape")
    expect(lightbox).to_be_hidden()
    expect(cover).to_be_focused()
    assert page.url == detail_url
    page.keyboard.press("Escape")
    expect(page).to_have_url(list_url)
    expect(page.locator("[data-detail-panel]")).to_be_hidden()
    expect(card).to_be_focused()


def test_filter_escape_discards_draft_and_apply_restores_focus(browse: Page) -> None:
    page = browse
    toggle = page.locator("[data-filter-toggle]")
    panel = page.locator("[data-filter-panel]")
    option = panel.locator('[data-filter-value="continuing"]')
    before = page.url
    toggle.press("Enter")
    _check_panel(page, "filter")
    option.press("Space")
    expect(option).to_be_checked()
    expect(option).to_be_focused()
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(toggle).to_be_focused()
    assert page.url == before
    page.keyboard.press("Enter")
    expect(option).not_to_be_checked()
    option.press("Space")
    panel.locator(".filter-apply-mobile").press("Enter")
    expect(toggle).to_be_focused()
    expect(page.locator(".subject-row:visible")).to_have_count(1)


def test_browser_back_returns_to_the_same_result_and_scroll(browse: Page) -> None:
    page = browse
    before = page.url
    card, offset = _open_scrolled_card(page)
    key = card.locator("..").get_attribute("data-record-key")
    page.go_back()
    expect(page).to_have_url(before)
    expect(card).to_be_focused()
    expect(card.locator("..")).to_have_attribute("data-record-key", key)
    page.wait_for_function("y => Math.abs(scrollY - y) <= 2", arg=offset)


def test_resize_releases_background_and_reenters_mobile_detail(browse: Page) -> None:
    page = browse
    card, _ = _open_scrolled_card(page)
    page.set_viewport_size({"width": 1024, "height": 768})
    search = page.locator("[data-search]")
    page.wait_for_function("""() => [document.documentElement, document.body]
      .every(el => getComputedStyle(el).overflowY !== 'hidden')""")
    search.focus()
    expect(search).to_be_focused()
    page.set_viewport_size({"width": 393, "height": 852})
    _check_panel(page, "detail")
    page.keyboard.press("Escape")
    expect(card).to_be_focused()


def test_direct_archive_detail_keeps_only_exit_during_wait_and_failure(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    pending: list[Route] = []
    page.route("**/data/quarters/2026-04.json*", lambda route: pending.append(route))
    url = f"{site_server}/archive/index.html?year=2026&occ=2026-04.premiere#bgm-101"
    page.goto(url)
    panel = page.locator("[data-detail-panel]")
    close = panel.locator("[data-detail-close]")
    expect(panel.locator(".loading-state")).to_be_visible()
    expect(close).to_be_focused(timeout=1500)
    for key in ("Tab", "Shift+Tab"):
        page.keyboard.press(key)
        expect(close).to_be_focused()
    assert len(pending) == 1
    pending[0].fulfill(status=503, body="Unavailable")
    expect(panel).to_contain_text("当前资料详情未完整生成")
    expect(close).to_be_focused()
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(page.locator(
        '[data-subject-id="101"][data-quarter="2026-04"] [data-open-subject]'
    )).to_be_focused()


def test_unavailable_archive_occurrence_locks_only_visible_mobile_detail(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    missing = "occ=2026-04.premiere#bgm-999999"
    online = f"{site_server}/archive/index.html?year=2026&{missing}"
    detail = page.locator("[data-detail-panel]")
    search = page.locator("[data-search]")
    unlocked = """() => [document.body, document.documentElement].every(
      node => getComputedStyle(node).overflowY !== 'hidden'
    )"""
    page.goto(online)
    expect(detail).to_contain_text("播出记录当前不可用")
    expect(detail.locator("[data-detail-close]")).to_be_focused()
    page.keyboard.press("Escape")
    expect(search).to_be_focused()
    assert page.evaluate(unlocked)
    assert "occ=" not in page.url and not page.url.endswith("#bgm-999999")

    page.set_viewport_size({"width": 1024, "height": 768})
    page.goto(online)
    expect(detail).to_contain_text("播出记录当前不可用")
    assert page.evaluate(unlocked)
    search.focus()
    expect(search).to_be_focused()

    page.set_viewport_size({"width": 393, "height": 852})
    page.goto(f"{site_server}/archive/index.html?local=1&{missing}")
    expect(page.locator("[data-scope-summary]")).to_contain_text("本机未能提供")
    expect(detail).to_be_hidden()
    assert page.evaluate(unlocked)
    assert page.locator(".master-pane").evaluate("node => node.inert")
    year = page.locator("[data-scope-choice=year]")
    year.click()
    expect(search).to_be_enabled()
    page.wait_for_function("!document.querySelector('.master-pane').inert")
    search.focus()
    expect(search).to_be_focused()
