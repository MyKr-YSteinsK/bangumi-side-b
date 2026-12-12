"""Return from a detail to the same visible occurrence without moving the list."""

from __future__ import annotations

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


def _open(page: Page, url: str) -> None:
    page.goto(url)
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    expect(page.locator(".subject-row:visible").first).to_be_visible()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("mode", ["grid", "list"])
@pytest.mark.parametrize("via_history", [True, False])
def test_return_mark_is_local_and_expires_without_blur(
    motion_browser: Browser, site_server: str, section: str,
    mode: str, via_history: bool,
) -> None:
    page = motion_browser.new_page(
        has_touch=True, is_mobile=True, service_workers="block",
        color_scheme="dark" if via_history else "light",
        viewport={"width": 360 if via_history else 393, "height": 852},
        reduced_motion="reduce" if via_history else "no-preference",
    )
    try:
        page.set_default_timeout(8000)
        if mode == "list":
            page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
        _open(page, f"{site_server}/{section}/index.html")
        before = page.url
        card = page.locator(".subject-row:visible [data-open-subject]").nth(8)
        card.evaluate("""node => {
          node.querySelector('.subject-row__title').textContent = '长片名'.repeat(25);
          node.scrollIntoView({block: 'center'});
          window.originalCard = node;
        }""")
        expect(card.locator(".subject-row__cover--missing")).to_be_visible()
        page.wait_for_function("""() => !window.originalCard.closest('article')
          .getAnimations({subtree:true}).some(a => a.playState === 'running')""")
        box = card.bounding_box()
        assert box
        initial_scroll = page.evaluate("scrollY")
        initial_history = page.evaluate("history.length")
        initial_key = card.locator("..").get_attribute("data-record-key")
        initial_count = page.locator(".subject-row:visible").count()
        initial_width = page.evaluate("document.documentElement.scrollWidth")
        card.tap()
        close = page.locator("[data-detail-panel] [data-detail-close]")
        expect(close).to_be_visible()
        assert page.locator("[data-returned]").count() == 0
        if via_history:
            page.go_back()
        else:
            close.tap()
        expect(page).to_have_url(before)
        expect(card).to_be_focused()
        expect(card).to_have_attribute("data-returned", "", timeout=800)
        assert page.locator("[data-returned]").count() == 1
        assert page.locator(".subject-row:visible").count() == initial_count
        assert card.locator("..").get_attribute("data-record-key") == initial_key
        assert page.evaluate("history.length") == initial_history + 1
        assert page.evaluate("document.documentElement.scrollWidth") == initial_width
        assert abs(page.evaluate("scrollY") - initial_scroll) <= 1
        assert card.bounding_box() == pytest.approx(box, abs=1)
        mark = card.evaluate("""node => {
          const style = getComputedStyle(node,'::before');
          const r = node.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + 1, r.top + r.height / 2);
          return [node === window.originalCard, node.contains(hit),
            style.pointerEvents, style.borderInlineStartWidth, style.animationName];
        }""")
        name = "none" if via_history else "return-to-record"
        assert mark == [True, True, "none", "3px", name]
        page.locator("[data-returned]").wait_for(state="detached", timeout=3000)
        expect(card).to_be_focused()
        assert card.bounding_box() == pytest.approx(box, abs=1)
    finally:
        page.close()


def test_occurrence_handoff_and_query_cancel(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    _open(page, f"{site_server}/archive/index.html?year=2026&q=101")
    first, second = [
        page.locator(f'[data-quarter="2026-{month}"].subject-row [data-open-subject]')
        for month in ("04", "07")
    ]
    close = page.locator("[data-detail-panel] [data-detail-close]")
    for card, other in ((first, second), (second, first)):
        card.click()
        expect(close).to_be_visible()
        assert page.locator("[data-returned]").count() == 0
        close.click()
        page.wait_for_function("!location.hash")
        expect(card).to_have_attribute("data-returned", "")
        assert other.get_attribute("data-returned") is None
    search = page.locator("[data-search]")
    search.fill("303")
    expect(search).to_be_focused()
    assert page.locator("[data-returned]").count() == 0
    search.fill("101")
    expect(second).to_be_visible()
    assert page.locator("[data-returned]").count() == 0


@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_keyboard_return_uses_outline_only(
    motion_page: Page, site_server: str, section: str
) -> None:
    page = motion_page
    page.set_viewport_size({"width": 1280, "height": 850})
    _open(page, f"{site_server}/{section}/index.html")
    card = page.locator(".subject-row:visible [data-open-subject]").first
    card.press("Enter")
    page.locator("[data-detail-panel] [data-detail-close]").press("Enter")
    page.wait_for_function("!location.hash")
    expect(card).to_be_focused()
    assert card.evaluate("""e => e.matches(':focus-visible')
      && parseFloat(getComputedStyle(e).outlineWidth) >= 3""")
    assert page.locator("[data-returned]").count() == 0
