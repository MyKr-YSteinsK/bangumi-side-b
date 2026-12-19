"""Touch landscape uses a phone workspace and keeps the reader on the same card."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server
from tests.test_site_builder import _build_fixture

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture(scope="session")
def mobile_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("rotation")
    builder, _ = _build_fixture(
        root, include_same_quarter_tv=True, extra_same_quarter_tv=58,
    )
    builder.build()
    return root / "dist" / "site"


def _frames(page: Page) -> None:
    page.evaluate("""async () => {
      for (let i=0;i<3;i++) await new Promise(requestAnimationFrame);
    }""")


def _open(page: Page, server: str, section: str, query: str = "") -> None:
    page.goto(f"{server}/{section}/index.html{query}")
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    expect(page.locator(".subject-row:visible").first).to_be_visible()


def _target(node: Locator) -> None:
    expect(node).to_be_visible()
    info = node.evaluate("""el => {
      const r = el.getBoundingClientRect();
      const hit = document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
      const inset = name => parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--safe-area-"+name));
      return {label: el.innerText || el.getAttribute('aria-label'),
        size: [r.x, r.y, r.width, r.height],
        inside: r.left >= inset("left")-1 && r.right <= innerWidth-inset("right")+1
          && r.top >= inset("top")-1 && r.bottom <= innerHeight-inset("bottom")+1,
        hit: el.contains(hit)};
    }""")
    assert info["hit"] and info["inside"] and min(info["size"][2:]) >= 44, info


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("mode", ["grid", "list"])
@pytest.mark.parametrize("detail", [False, True])
def test_phone_keeps_record_through_turn_and_history(
    motion_browser: Browser, site_server: str, section: str, mode: str, detail: bool,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    quarter = section != "archive"
    try:
        if mode == "list":
            page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
        _open(page, site_server, section, "" if quarter else "?year=2026&page=2")
        url = page.url
        rows = page.locator(".subject-row:visible")
        assert rows.count() == (60 if quarter else 20)
        index = 30 if quarter else (12 if mode == "grid" else 8)
        row = rows.nth(index)
        card = row.locator("[data-open-subject]")
        row.evaluate("""node => {
          window.reading = node;
          window.readingKey = node.dataset.recordKey;
          scrollBy({top:node.getBoundingClientRect().top-78, behavior:'instant'});
        }""")
        _frames(page)

        def same_position() -> None:
            _frames(page)
            assert row.evaluate("""node => node === window.reading
              && node.dataset.recordKey === window.readingKey
              && Math.abs(node.getBoundingClientRect().top-78) <= 2""")
            assert rows.count() == (60 if quarter else 20)
            expect(page.locator("main")).to_have_attribute("data-view-mode", mode)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        same_position()
        if detail:
            card.tap()
            expect(page.locator("[data-detail-close]")).to_be_visible()
            assert "#bgm-" in page.url
        location = page.url
        page.set_viewport_size({"width": 852, "height": 393})
        same_position()
        assert page.url == location
        if detail:
            panel = page.locator("[data-detail-panel]")
            expect(panel).to_have_attribute("aria-modal", "true")
            assert page.locator(".master-pane").evaluate("n => n.inert")
            close = panel.locator("[data-detail-close]")
            _target(close)
            if mode == "list":
                close.tap()
            else:
                page.go_back()
            expect(page).to_have_url(url)
            expect(card).to_be_focused()
            same_position()

        page.set_viewport_size({"width": 852, "height": 325})
        same_position()
        page.set_viewport_size({"width": 393, "height": 852})
        same_position()
        expect(page).to_have_url(url)
        assert page.locator("[data-pager]").is_visible() == (not quarter)
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_phone_first_detail_and_end_of_results_through_turns(
    motion_browser: Browser, site_server: str, section: str,
) -> None:
    portrait = {"width": 393, "height": 852}
    landscape = {"width": 852, "height": 393}
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        page.emulate_media(reduced_motion="no-preference")
        _open(page, site_server, section)
        url = page.url
        first = page.locator(".subject-row:visible [data-open-subject]").first
        # Locator.tap() can scroll the first row before sending its touch.
        x, y = first.evaluate("""el => {
          const r = el.getBoundingClientRect();
          return [r.left + r.width/2, r.top + 80];
        }""")
        page.touchscreen.tap(x, y)
        expect(page.locator("[data-detail-close]")).to_be_visible()
        assert page.evaluate("scrollY") == 0
        page.set_viewport_size(landscape)
        _frames(page)
        page.go_back()
        expect(page).to_have_url(url)
        _frames(page)
        assert page.evaluate("scrollY") == 0

        page.set_viewport_size(portrait)
        _frames(page)
        for view in ("list", "grid"):
            page.locator(f"button[data-view-mode={view}]").tap()
            expect(page.locator("main")).to_have_attribute("data-view-mode", view)
            assert page.evaluate("""
              innerWidth === 393 && document.documentElement.scrollWidth <= 393
            """)
            page.evaluate("""
              scrollTo({top:document.scrollingElement.scrollHeight, behavior:'instant'})
            """)
            _frames(page)
            for size in (landscape, portrait):
                page.set_viewport_size(size)
                _frames(page)
                assert page.evaluate("""
                  Math.abs(document.scrollingElement.scrollHeight
                    - innerHeight - scrollY) <= 1
                """)
                expect(page.locator(".subject-row:visible").last).to_be_in_viewport()
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_rapid_phone_turns_return_to_the_same_record(
    motion_browser: Browser, site_server: str, section: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        _open(page, site_server, section)
        index = 30 if section != "archive" else 12
        row = page.locator(".subject-row:visible").nth(index)
        row.evaluate("""n => {
          scrollBy({top:n.getBoundingClientRect().top-78, behavior:'instant'});
        }""")
        _frames(page)
        for _ in range(3):
            page.set_viewport_size({"width": 852, "height": 393})
            page.set_viewport_size({"width": 393, "height": 852})
        _frames(page)
        assert row.evaluate("n => Math.abs(n.getBoundingClientRect().top - 78) <= 2")
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("height,scale", [(393, 100), (325, 100), (325, 200)])
def test_short_touch_controls_and_last_options(
    motion_browser: Browser, site_server: str, section: str, height: int, scale: int,
) -> None:
    page = phone_page(motion_browser, 852, height, scale)
    quarter = section != "archive"
    try:
        _open(page, site_server, section)
        top = page.locator(".subject-row:visible").first.evaluate(
            "n => n.getBoundingClientRect().top"
        )
        if scale == 100:
            assert 0 < top <= (165 if quarter else 218)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        controls = page.locator(
            ":is(.brand, [data-mobile-menu-toggle], .quarter-nav__items :is(button,a),"
            ".scope-tabs button, .archive-selector .select-trigger, "
            ".archive-browser__toolbar button, "
            ".browser-controls :is(button,input)):visible"
        )
        for control in controls.all():
            if scale > 100:
                control.evaluate("n => n.scrollIntoView({block:'center'})")
            _target(control)
        layers = [
            ("[data-mobile-menu-toggle]", "[data-mobile-menu]", "a"),
            ("[data-sort-toggle]", "[data-sort-popover]", "button"),
        ]
        if quarter:
            layers.append(("[data-quarter-selector]", "[data-quarter-sheet]", "a"))
        else:
            layers.extend([
                ("#archive-year .select-trigger", "[role=listbox]", "button"),
                ("[data-page-size] .select-trigger", "[role=listbox]", "button"),
            ])
        for selector, surface, option in layers:
            trigger = page.locator(selector)
            trigger.evaluate("n => n.scrollIntoView({block:'center'})")
            _frames(page)
            trigger.tap()
            panel = page.locator(f"{surface}:visible")
            expect(panel).to_be_visible()
            last = panel.locator(f"{option}:visible").last
            panel.evaluate("node => { node.scrollTop = node.scrollHeight }")
            _frames(page)
            _target(last)
            assert panel.evaluate("n => n.scrollWidth <= n.clientWidth+1")
            if selector.startswith("[data-page-size]"):
                last.tap()
                expect(trigger).to_have_text("50")
            else:
                page.keyboard.press("Escape")
            expect(panel).to_be_hidden()
    finally:
        page.context.close()
