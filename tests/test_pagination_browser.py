"""Exercise real pager hit targets and page-to-detail keyboard handoff."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


def _check_bar(page: Page, current: int, count: int) -> None:
    bar = page.locator("[data-pager]")
    expect(bar.locator("[aria-current=page]")).to_have_text(f"{current:02d}")
    bar.scroll_into_view_if_needed()
    buttons = bar.get_by_role("button")
    assert buttons.first.get_attribute("aria-label") == "上一页"
    assert buttons.last.get_attribute("aria-label") == "下一页"
    assert buttons.first.is_disabled() == (current == 1)
    assert buttons.last.is_disabled() == (current == count)
    assert bar.get_by_label("第 1 页", exact=True).is_visible()
    assert bar.get_by_label(f"第 {count} 页", exact=True).is_visible()
    geometry = bar.evaluate("""el => {
      const controls = [...el.querySelectorAll('button')];
      const rects = controls.map(b => b.getBoundingClientRect());
      const box = el.getBoundingClientRect();
      return {
        rows: new Set(rects.map(r => Math.round(r.y))).size,
        fits: rects.every(r => r.width >= 44 && r.height >= 44
          && r.left >= box.left - 1 && r.right <= box.right + 1),
        hits: rects.every((r,i) => controls[i].contains(document.elementFromPoint(
          r.left + r.width/2, r.top + r.height/2))),
        gaps: [...el.querySelectorAll('[data-ellipsis]')].every(
          n => n.tabIndex === -1 && n.getAttribute('aria-hidden') === 'true'),
      };
    }""")
    assert geometry == {"rows": 1, "fits": True, "hits": True, "gaps": True}


@pytest.mark.parametrize("width", [360, 393, 480, 768, 852, 1024, 1280])
def test_long_archive_pager(
    motion_browser: Browser, mobile_site: Path, site_server: str, width: int
) -> None:
    catalog = json.loads((mobile_site / "data/catalog/2026.json").read_bytes())
    row = next(r for r in catalog["records"] if r["id"] == 303)
    catalog["records"] = [{**row, "id": i + 1000} for i in range(229)]
    page = motion_browser.new_page(
        has_touch=True,
        viewport={"width": width, "height": 393 if width == 852 else 852},
        reduced_motion="reduce", service_workers="block",
        color_scheme="dark" if width in (360, 768, 1280) else "light",
    )
    try:
        page.set_default_timeout(8000)
        page.route(
            "**/data/catalog/2026.json", lambda route: route.fulfill(json=catalog)
        )
        page.goto(f"{site_server}/archive/index.html?year=2026")
        bar = page.locator("[data-pager]")
        _check_bar(page, 1, 12)
        for _ in range(5):
            bar.get_by_label("下一页").tap()
        _check_bar(page, 6, 12)
        assert page.locator(".subject-row:visible").count() == 20
        assert page.locator("[data-detail-panel]").is_hidden()
        url = page.url
        history = page.evaluate("history.length")
        bar.locator("[aria-current]").tap()
        assert page.evaluate("history.length") == history
        page.locator("button[data-view-mode=list]").click()
        expect(page).to_have_url(url)
        _check_bar(page, 6, 12)
        bar.get_by_label("第 12 页").tap()
        _check_bar(page, 12, 12)
        assert page.locator(".subject-row:visible").count() == 9
        page.go_back()
        expect(page).to_have_url(url)
        _check_bar(page, 6, 12)
        page.go_forward()
        _check_bar(page, 12, 12)
        bar.get_by_label("上一页").tap()
        _check_bar(page, 11, 12)
    finally:
        page.close()


@pytest.mark.parametrize("section", ["archive", "2026-07"])
def test_key_turn_opens_first_result_and_search_keeps_focus(
    motion_page: Page, site_server: str, section: str
) -> None:
    page = motion_page
    page.set_viewport_size({"width": 1024, "height": 768})
    page.goto(f"{site_server}/{section}/index.html")
    bar = page.locator("[data-pager]")
    _check_bar(page, 1, 2)
    bar.get_by_label("下一页").focus()
    page.keyboard.press("Enter")
    first = page.locator(".subject-row:visible [data-open-subject]").first
    expect(first).to_be_focused()
    expect(first).to_be_in_viewport()
    assert first.evaluate("e => e.matches(':focus-visible')")
    assert page.locator("[data-detail-panel]").is_hidden()
    page.keyboard.press("Enter")
    expect(page.locator("[data-detail-panel]")).to_be_visible()
    page.locator("[data-detail-panel] [data-detail-close]").click()
    expect(first).to_be_focused()
    _check_bar(page, 2, 2)
    search = page.locator("[data-search]")
    for query in ("101", "no-results-xyz", ""):
        search.fill(query)
        if query:
            expect(bar).to_be_hidden()
        else:
            expect(bar).to_be_visible()
        expect(search).to_be_focused()
    page.set_viewport_size({"width": 393, "height": 852})
    if section == "archive":
        _check_bar(page, 1, 2)
    else:
        expect(bar).to_be_hidden()
        expect(page.locator(".subject-row:visible")).to_have_count(26)
    expect(search).to_be_focused()


def test_compact_page_window_preserves_boundaries(
    motion_page: Page, site_server: str
) -> None:
    page = motion_page
    page.goto(f"{site_server}/archive/index.html")
    windows = page.evaluate("""() => {
      const cases = [];
      for (const count of [1, 2, 4, 5, 6, 7, 8, 20, 1001]) {
        const steps = [1, 2, 3, Math.ceil(count / 2), count - 2, count - 1, count];
        for (const current of new Set(steps)) {
          if (current < 1 || current > count) continue;
          cases.push([count, current,
            window.BsbArchive.paginationTokens(current, count, true)]);
        }
      }
      return cases;
    }""")
    for count, current, tokens in windows:
        assert len(tokens) <= 5
        assert tokens[0] == 1 and tokens[-1] == count and current in tokens
        numbers = [n for n in tokens if n != "ellipsis"]
        assert numbers == sorted(set(numbers))
        for index, token in enumerate(tokens[1:], 1):
            if token == "ellipsis":
                assert tokens[index + 1] > tokens[index - 1] + 1
            elif tokens[index - 1] != "ellipsis":
                assert token == tokens[index - 1] + 1
