"""Original covers, bounded retries and dialog ownership on generated pages."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, Route, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

PANEL = "[data-detail-panel]"
ORIGINAL = "**/covers/101.webp*"
DIALOG = "dialog.cover-lightbox"


@pytest.fixture(params=["2026-07", "archive"])
def browse(request: pytest.FixtureRequest, site_server: str) -> str:
    return f"{site_server}/{request.param}/index.html"


def _card(page: Page, subject: int) -> Locator:
    return page.locator(
        f'.subject-row:visible[data-subject-id="{subject}"] [data-open-subject]'
    ).first


def _geometry(panel: Locator) -> list[float]:
    return panel.evaluate("""p => {
      const cover = p.querySelector('.detail-cover-button').getBoundingClientRect();
      return [cover.width, cover.height,
        ...['.detail-titles', '.detail-facts', '.detail-summary'].map(selector =>
          p.querySelector(selector).getBoundingClientRect().top + p.scrollTop)];
    }""")


@pytest.mark.parametrize("width", [393, 1280])
def test_failed_cover_retries_once_and_reuses_the_original(
    motion_browser: Browser, browse: str, width: int, mobile_site: Path,
) -> None:
    mobile = width < 768
    page = motion_browser.new_page(
        service_workers="block", viewport={"width": width, "height": 852},
        has_touch=mobile, color_scheme="dark" if mobile else "light",
        reduced_motion="reduce" if mobile else "no-preference",
    )
    pending: list[Route] = []
    try:
        page.set_default_timeout(10000)
        page.route(ORIGINAL, lambda route: pending.append(route))
        page.goto(browse)
        expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
        page.locator("[data-search]").fill("101")
        card = _card(page, 101)
        card.scroll_into_view_if_needed()
        thumb = card.locator("img")
        expect(thumb).to_have_attribute("src", re.compile(".*previews/.*"))
        page.wait_for_function(
            "img => img.naturalWidth > 0", arg=thumb.element_handle()
        )
        assert not pending
        with page.expect_request(ORIGINAL):
            card.click()
        panel = page.locator(PANEL)
        cover = panel.locator(".detail-cover-button")
        expect(cover).to_have_accessible_name("封面加载中")
        expect(cover).to_be_disabled()
        expect(panel.locator("h2")).to_contain_text("101")
        expect(panel.locator(".detail-summary")).to_be_visible()
        initial = _geometry(panel)
        url = page.url
        pending[0].fulfill(status=404, body="missing")
        expect(cover).to_have_accessible_name("重新加载封面")
        assert _geometry(panel) == pytest.approx(initial, abs=1)
        expect(panel.locator("[data-lightbox], img")).to_have_count(0)
        expect(page.locator(DIALOG)).to_have_count(0)
        assert len(pending) == 1
        with page.expect_request(ORIGINAL):
            cover.tap() if mobile else cover.click()
        expect(cover).to_be_disabled()
        cover.evaluate("button => button.click()")
        pending[1].fulfill(body=b"invalid WebP", content_type="image/webp")
        expect(cover).to_have_accessible_name("重新加载封面")
        assert len(pending) == 2
        assert _geometry(panel) == pytest.approx(initial, abs=1)
        with page.expect_request(ORIGINAL):
            cover.press("Enter")
        expect(cover).to_be_focused()
        pending[2].fulfill(
            path=mobile_site / "covers/101.webp", headers={"Cache-Control": "no-store"}
        )
        expect(cover).to_have_accessible_name("查看封面")
        prop = 'p => p.style.getPropertyValue("--poster-tint")'
        assert panel.evaluate(prop) == "#8a3147"
        expect(cover).to_be_focused()
        assert _geometry(panel) == pytest.approx(initial, abs=1)
        cover.locator("img").evaluate("img => window.loadedCover = img")
        for method in ("escape", "backdrop"):
            cover.tap() if mobile else cover.press("Enter")
            dialog = page.locator(DIALOG)
            expect(dialog).to_be_visible()
            expect(dialog).to_have_accessible_name("查看 中文 101 封面")
            assert dialog.locator("img").evaluate(
                "i => i === window.loadedCover && i.naturalWidth > 0"
            )
            dialog.locator("img").click()
            expect(dialog).to_be_visible()
            if method == "escape":
                page.keyboard.press("Escape")
            else:
                dialog.click(position={"x": 2, "y": 2})
            expect(dialog).to_have_count(0)
            expect(cover).to_be_focused()
            assert cover.locator("img").evaluate("i => i === window.loadedCover")
            assert page.url == url
        assert len(pending) == 3
        assert len({route.request.url for route in pending}) == 1
        assert "?v=" in pending[0].request.url
    finally:
        page.context.close()


@pytest.mark.parametrize("late_failure", [False, True])
def test_late_cover_cannot_own_another_record(
    motion_browser: Browser, browse: str, late_failure: bool,
) -> None:
    page = motion_browser.new_page(
        service_workers="block", viewport={"width": 1280, "height": 852},
        reduced_motion="reduce",
    )
    pending: list[Route] = []
    try:
        page.set_default_timeout(10000)
        page.route(ORIGINAL, lambda route: pending.append(route))
        page.goto(browse)
        expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
        search = page.locator("[data-search]")
        search.fill("101")
        with page.expect_request(ORIGINAL):
            _card(page, 101).click()
        panel = page.locator(PANEL)
        pending_button = panel.locator(".detail-cover-button")
        expect(pending_button).to_be_disabled()
        pending_button.evaluate("node => window.olderCover = node")
        panel.locator("[data-detail-close]").click()
        search.fill("303")
        _card(page, 303).click()
        expect(panel.locator(".detail-cover--missing")).to_have_text("暂无封面")
        other_url = page.url
        if late_failure:
            pending[0].abort()
        else:
            pending[0].continue_()
        page.wait_for_function("!window.olderCover.disabled")
        expect(panel.locator("h2")).to_contain_text("303")
        expect(panel.locator(".detail-cover--missing")).to_be_visible()
        expect(panel.locator("img, [data-lightbox]")).to_have_count(0)
        assert not panel.evaluate('p => p.style.getPropertyValue("--poster-tint")')
        assert page.url == other_url
        assert len(pending) == 1
        page.unroute(ORIGINAL)
        panel.locator("[data-detail-close]").click()
        search.fill("101")
        _card(page, 101).click()
        panel.locator("[data-lightbox]").click()
        expect(page.locator(DIALOG)).to_be_visible()
        page.go_back()
        expect(panel).to_be_hidden()
        expect(page.locator(DIALOG)).to_have_count(0)
    finally:
        page.context.close()
