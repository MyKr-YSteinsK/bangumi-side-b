"""Recover from an empty search without losing the query or keyboard focus."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

QUERY = '[data-active-filter-type="query"]'
EMPTY = "[data-no-results]"
SEARCH = "[data-search]"
LONG = "夏天没有寄出的那封信" * 6


def _open(page: Page, url: str) -> None:
    page.goto(url)
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("width", [360, 393, 768, 1024, 1280])
def test_empty_search_edit_and_clear(
    motion_browser: Browser, site_server: str, section: str, width: int,
) -> None:
    page = motion_browser.new_page(
        service_workers="block", has_touch=True,
        viewport={"width": width, "height": 852},
        color_scheme="dark" if width in (360, 1024) else "light",
        reduced_motion="reduce" if width == 360 else "no-preference",
    )
    try:
        page.set_default_timeout(8000)
        _open(page, f"{site_server}/{section}/index.html")
        card = page.locator(".subject-row:visible").first
        expect(card).to_be_visible()
        original_y = card.evaluate("e => e.getBoundingClientRect().top + scrollY")
        search, chip = page.locator(SEARCH), page.locator(QUERY)
        search.fill("101")
        chip.evaluate("el => {window.initialChip = el}")
        search.fill(LONG)
        expect(page.locator(EMPTY)).to_be_visible()
        expect(search).to_have_value(LONG)
        expect(chip).to_have_text(f"搜索：{LONG} ×")
        assert chip.evaluate("""e => {
          const strip = e.parentElement;
          const rect = strip.getBoundingClientRect();
          const x = e.lastElementChild.getBoundingClientRect();
          const hit = document.elementFromPoint(x.left + x.width/2, x.top + x.height/2);
          return e === window.initialChip
            && x.right <= rect.right && x.left >= rect.left
            && strip.scrollWidth <= strip.clientWidth + 1 && e.contains(hit);
        }""")
        for name in ("修改搜索", "清除搜索"):
            action = page.locator(EMPTY).get_by_role("button", name=name)
            assert action.evaluate("""e => {
              const r = e.getBoundingClientRect();
              const hit = document.elementFromPoint(
                r.left + r.width/2, r.top + r.height/2);
              return r.height >= 44 && r.width >= 44 && e.contains(hit);
            }""")
        url = page.url
        page.get_by_role("button", name="修改搜索").tap()
        expect(search).to_be_focused()
        assert search.evaluate("e => e.selectionEnd - e.selectionStart") == len(LONG)
        assert page.url == url
        page.keyboard.type("303")
        expect(page.locator(EMPTY)).to_be_hidden()
        expect(page.locator(".subject-row:visible")).to_have_count(1)
        search.fill("X" * 144)
        expect(page.locator(EMPTY)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("[data-scope-panel]").evaluate(
            "p => !p.clientWidth || p.scrollWidth <= p.clientWidth + 1"
        )
        page.locator("[data-clear-all]").press("Enter")
        expect(search).to_be_focused()
        expect(search).to_have_value("")
        expect(page.locator(EMPTY)).to_be_hidden()
        expect(chip).to_have_count(0)
        expect(card).to_be_visible()
        page.wait_for_function("""y => {
          const row = document.querySelector('.subject-row:not([hidden])');
          return row && Math.abs(row.getBoundingClientRect().top + scrollY - y) <= 1;
        }""", arg=original_y)
    finally:
        page.close()


def test_clear_one_or_all_restores_shared_filters(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    url = f"{site_server}/archive/index.html?year=2026&q=missing&sort=score-asc"
    _open(page, f"{url}&section=continuing&size=10")
    clear = page.locator("[data-clear-all]")
    expect(clear).to_have_text("清除全部")
    search = page.locator(SEARCH)
    page.locator("[data-edit-query]").click()
    expect(search).to_be_focused()
    section = page.locator('[data-active-filter-type="sections"]')
    expect(section).to_be_visible()
    applied = page.url
    page.locator(QUERY).press("Enter")
    expect(section).to_be_focused()
    expect(page.locator(".subject-row:visible")).to_have_count(1)
    expect(search).to_have_value("")
    section.press("Enter")
    expect(search).to_be_focused()
    page.go_back()
    expect(section).to_be_visible()
    page.go_back()
    expect(page).to_have_url(applied)
    expect(clear).to_be_visible()
    clear.press("Enter")
    expect(search).to_be_focused()
    expect(page.locator("[data-active-filters]")).to_be_hidden()
    params = parse_qs(urlsplit(page.url).query)
    assert params == {"year": ["2026"], "sort": ["score-asc"], "size": ["10"]}


def test_absent_medium_has_no_clear_action(
    motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    _open(page, f"{site_server}/2026-04/index.html")
    page.locator('[data-media-mode="movie"]').click()
    empty = page.locator(EMPTY)
    expect(empty).to_contain_text("当前范围暂无剧场版")
    expect(empty.get_by_role("button")).to_have_count(0)
    page.locator('[data-media-mode="tv"]').click()
    expect(empty).to_be_hidden()
    expect(page.locator(".subject-row:visible")).to_have_count(1)


def test_long_filter_can_be_removed_from_draft_or_applied_strip(
    motion_page: Page, mobile_site: Path, site_server: str,
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 360, "height": 800})
    catalog = json.loads((mobile_site / "data/catalog/2026.json").read_bytes())
    for record in catalog["records"]:
        if record["id"] == 303:
            record.update(source=LONG, allowed_tags=["奇幻"])
    page.route(
        "**/data/catalog/2026.json", lambda route: route.fulfill(json=catalog)
    )
    query = urlencode({"year": 2026, "source": LONG, "tag": "奇幻"})
    _open(page, f"{site_server}/archive/index.html?{query}")
    applied = page.locator('[data-active-filter-type="sources"]')
    expect(applied).to_have_text(f"来源：{LONG} ×")
    original = page.url
    page.locator("[data-filter-toggle]").click()
    draft = page.locator("[data-filter-workspace-active] button").first
    expect(draft).to_have_text(f"来源：{LONG} ×")
    fits = """e => {
      const x = e.lastElementChild.getBoundingClientRect();
      return x.right <= e.parentElement.getBoundingClientRect().right
        && e.firstChild.clientWidth < e.firstChild.scrollWidth;
    }"""
    assert draft.evaluate(fits)
    draft.locator("span").last.click()
    page.locator("[data-filter-close]").click()
    expect(page).to_have_url(original)
    expect(applied).to_be_visible()
    assert applied.evaluate(fits)
    applied.locator("span").last.click()
    expect(applied).to_have_count(0)
    assert parse_qs(urlsplit(page.url).query) == {"year": ["2026"], "tag": ["奇幻"]}
