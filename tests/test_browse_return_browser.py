"""A single phone shortcut can reach the toolbar from a deep results list."""

from __future__ import annotations

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_phone_rotation_browser import _frames, _open, _target
from tests.test_phone_rotation_browser import mobile_site as mobile_site
from tests.test_phone_rotation_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

BUTTON = "[data-browse-return] button"
FLOAT = "[data-browse-return][data-floating]"


def _move(page: Page, y: float) -> None:
    page.evaluate("y => scrollTo({top:y, behavior:'instant'})", y)
    _frames(page)


def _length(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollHeight - innerHeight")


def _backtrack(page: Page) -> int:
    depth = round(_length(page) * .65)
    _move(page, depth)
    _move(page, depth - 72)
    expect(page.locator(FLOAT)).to_have_count(1)
    _target(page.locator(BUTTON))
    return depth - 72


@pytest.mark.parametrize("section", ["archive", "2026-07"])
@pytest.mark.parametrize("width,height,scale", [(393, 852, 100), (852, 325, 200)])
def test_reveal_on_reverse_then_return_without_changing_browse_state(
    motion_browser: Browser, site_server: str,
    section: str, width: int, height: int, scale: int,
) -> None:
    page = phone_page(motion_browser, width, height, scale)
    try:
        archive = section == "archive"
        query = "?year=2026&q=3&page=2" if archive else ""
        _open(page, site_server, section, query)
        button = page.get_by_role("button", name="回到顶部")
        mode = "list" if width == 393 else "grid"
        page.locator(f'button[data-view-mode="{mode}"]').tap()
        if not archive:
            page.locator("[data-search]").fill("3")
            page.locator("[data-search]").blur()
        _frames(page)
        url = page.url
        history = page.evaluate("history.length")
        length = _length(page)
        depth = round(length * .72)
        _move(page, depth)
        expect(button).not_to_be_in_viewport()
        _move(page, depth - 20)
        expect(button).not_to_be_in_viewport()
        _move(page, depth - 72)
        _target(button)
        assert button.evaluate("n => !n.getAnimations().length")
        assert _length(page) == length
        _move(page, depth - 40)
        expect(button).not_to_be_in_viewport()
        _move(page, depth - 112)
        _target(button)
        rect = button.bounding_box()
        assert rect
        x = rect["x"] + rect["width"] / 2
        y = rect["y"] + rect["height"] / 2
        # The first tap moves the list. The second must not open the cover
        # that would otherwise be at the original button coordinates.
        page.touchscreen.tap(x, y)
        page.touchscreen.tap(x, y)
        expect(button).to_be_enabled()
        expect(page.locator("#main-content")).to_be_focused()
        assert page.evaluate("scrollY") == 0
        expect(page.locator("[data-detail-panel]")).to_be_hidden()
        expect(page.locator("[data-search]")).to_have_value("3")
        expect(page.locator("main")).to_have_attribute("data-view-mode", mode)
        expect(button).not_to_be_in_viewport()
        _move(page, length)
        _target(button)
        expect(page.locator(FLOAT)).to_have_count(0)
        if archive:
            for item in page.locator("[data-pager] button").all():
                _target(item)
            expect(page.locator("[data-pager] [aria-current]")).to_have_text("02")
        button.press("Enter")
        expect(page.locator("#main-content")).to_be_focused()
        assert page.evaluate("scrollY") == 0
        page.keyboard.press("Tab")
        assert page.evaluate("""() =>
          document.querySelector("main").contains(document.activeElement)
          && !document.activeElement.matches('main, input, [data-open-subject]')
          && scrollY === 0""")
        assert page.evaluate("history.length") == history
        assert page.url == url
        assert _length(page) == length
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["archive", "2026-07"])
def test_scrolling_and_detail_return_do_not_leave_a_floating_target(
    motion_browser: Browser, site_server: str, section: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        _open(page, site_server, section)
        y = _backtrack(page)
        page.keyboard.press("Escape")
        expect(page.locator(FLOAT)).to_have_count(0)
        assert page.evaluate("scrollY") == y
        y = _backtrack(page)
        key = page.evaluate("""() => {
          const row = document.elementFromPoint(84, 320).closest('[data-record-key]');
          return row?.dataset.recordKey;
        }""")
        assert key
        page.touchscreen.tap(84, 320)
        expect(page.locator("[data-detail-close]")).to_be_visible()
        expect(page.locator(FLOAT)).to_have_count(0)
        expect(page.locator(BUTTON)).to_be_hidden()
        page.go_back()
        expect(page.locator("[data-detail-close]")).to_be_hidden()
        _frames(page)
        assert abs(page.evaluate("scrollY") - y) <= 1
        expect(page.locator(FLOAT)).to_have_count(0)
        expect(page.locator(
            f'[data-record-key="{key}"] [data-open-subject]'
        )).to_be_focused()
        _backtrack(page)
        page.set_viewport_size({"width": 852, "height": 393})
        _frames(page)
        expect(page.locator(FLOAT)).to_have_count(0)
        _backtrack(page)
        page.locator(BUTTON).tap()
        expect(page.locator(BUTTON)).to_be_enabled()
        page.locator("[data-search]").fill("no such title")
        expect(page.locator(BUTTON)).to_be_hidden()
        page.locator("[data-search]").fill("")
        expect(page.locator(BUTTON)).to_be_visible()
        page.set_viewport_size({"width": 1200, "height": 900})
        expect(page.locator(BUTTON)).to_be_hidden()
    finally:
        page.context.close()


def test_idle_releases_the_cover_but_keyboard_focus_keeps_the_target(
    motion_browser: Browser, site_server: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        page.emulate_media(reduced_motion="no-preference")
        _open(page, site_server, "2026-07")
        depth = _backtrack(page)
        button = page.locator(BUTTON)
        expect(page.locator(FLOAT)).to_have_count(0, timeout=6000)
        expect(button).not_to_be_in_viewport()
        assert page.evaluate("scrollY") == depth
        _backtrack(page)
        button.focus()
        # Stay focused for longer than the idle period, then use the keyboard.
        page.wait_for_timeout(3100)
        expect(button).to_be_focused()
        _target(button)
        page.keyboard.press("Space")
        expect(page.locator("main")).to_be_focused()
        assert page.evaluate("scrollY") == 0
    finally:
        page.context.close()


def test_changing_browser_height_and_turning_pages(
    motion_browser: Browser, site_server: str,
) -> None:
    page = phone_page(motion_browser, 852, 393, 100)
    try:
        _open(page, site_server, "archive", "?year=2026")
        depth = round(_length(page) * .65)
        _move(page, depth)
        _move(page, depth - 30)
        page.set_viewport_size({"width": 852, "height": 325})
        _frames(page)
        _move(page, depth - 62)
        _target(page.locator(BUTTON))
        _move(page, _length(page))
        expect(page.locator(FLOAT)).to_have_count(0)
        next_page = page.get_by_role("button", name="下一页")
        _target(next_page)
        next_page.tap()
        expect(page.locator("[data-pager] [aria-current]")).to_have_text("02")
        _frames(page)
        expect(page.locator(FLOAT)).to_have_count(0)
        _move(page, _length(page))
        _target(page.locator(BUTTON))
        page.locator(BUTTON).tap()
        expect(page.locator("[data-pager] [aria-current]")).to_have_text("02")
        assert page.evaluate("scrollY") == 0
        page.go_back()
        expect(page.locator("[data-pager] [aria-current]")).to_have_text("01")
        _frames(page)
        expect(page.locator(FLOAT)).to_have_count(0)
    finally:
        page.context.close()


def test_keyboard_traversal_does_not_summon_the_touch_shortcut(
    motion_browser: Browser, site_server: str,
) -> None:
    page = phone_page(motion_browser, 852, 325, 100)
    try:
        _open(page, site_server, "archive")
        page.locator('button[data-view-mode="list"]').tap()
        row = page.locator(".subject-row:visible [data-open-subject]").nth(14)
        row.evaluate("""n => {
          n.scrollIntoView({block:"center", behavior:"instant"});
          n.focus({preventScroll:true});
        }""")
        _frames(page)
        start = page.evaluate("scrollY")
        for _ in range(8):
            page.keyboard.press("Shift+Tab")
            _frames(page)
            expect(page.locator(FLOAT)).to_have_count(0)
        assert page.evaluate("scrollY") < start
        target = page.locator(".subject-row:visible [data-open-subject]").nth(6)
        expect(target).to_be_focused()
        # A touch that becomes a native scroll may keep the card focused.
        target.dispatch_event("pointerdown", {"pointerType": "touch"})
        target.dispatch_event("pointercancel", {"pointerType": "touch"})
        _backtrack(page)
        expect(target).to_be_focused()
    finally:
        page.context.close()
