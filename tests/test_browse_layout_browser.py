"""Check both browse toolbars on one generated site, including short viewports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

VIEWPORTS = (
    (360, 800), (393, 852), (430, 932), (768, 1024),
    (852, 393), (1024, 768), (1440, 900),
)


@pytest.mark.parametrize("width,height", VIEWPORTS)
@pytest.mark.parametrize("mode", ["grid", "list"])
@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_browse_toolbar_and_readability(
    motion_page: Page,
    site_server: str,
    section: str,
    mode: str,
    width: int,
    height: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": height})
    if mode == "list":
        page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    page.goto(f"{site_server}/{section}/index.html")
    page.wait_for_function("""mode => {
      const root = document.querySelector('main[data-archive-app]');
      return document.documentElement.dataset.browseHydrated === 'true'
        && root?.dataset.viewMode === mode && !root.querySelector('.master-pane').inert
        && root.querySelector('.subject-row:not([hidden])')?.getClientRects().length;
    }""", arg=mode)
    row = page.locator(".subject-row:visible").first
    first = row.evaluate("""node => {
      const font = s => parseFloat(getComputedStyle(node.querySelector(s)).fontSize);
      return {
        top: node.getBoundingClientRect().top,
        title: font('.subject-row__title'),
        meta: font('.subject-row__meta'),
      };
    }""")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    for selector in (
        "[data-search]", "[data-filter-toggle]", "[data-sort-toggle]",
        "button[data-view-mode=grid]", "button[data-view-mode=list]",
    ):
        assert page.locator(selector).is_visible()

    # A control can overflow the master pane without increasing document width.
    # Check the actual hit target, scrolling only if a short viewport requires it.
    controls = page.locator(
        ":is([data-mobile-menu-toggle], .quarter-nav a, .quarter-nav button, "
        ".scope-tabs button, .archive-selector .select-trigger, "
        ".browser-controls button, .browser-controls input, "
        ".archive-browser__toolbar button):visible"
    ).evaluate_all("""nodes => nodes.map(node => {
      let rect = node.getBoundingClientRect();
      if (rect.bottom > innerHeight || rect.top < 0) {
        node.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
        rect = node.getBoundingClientRect();
      }
      const hit = document.elementFromPoint(
        rect.left + rect.width / 2, rect.top + rect.height / 2
      );
      const bar = node.closest('.browser-controls')?.getBoundingClientRect();
      const panel = document.querySelector('.workspace').getBoundingClientRect();
      return {
        label: node.innerText || node.getAttribute('aria-label') || 'search',
        x: rect.x, y: rect.y, width: rect.width, height: rect.height,
        hit: node.contains(hit),
        contained: !bar || (rect.left >= bar.left - 1 && rect.right <= bar.right + 1),
        overlaps: panel.width > 0 && rect.right > panel.left && rect.left < panel.right
          && rect.bottom > panel.top && rect.top < panel.bottom,
      };
    })""")
    assert controls
    for control in controls:
        assert 0 <= control["x"] <= width - control["width"] + 1, control
        assert control["contained"] and not control["overlaps"], control
        assert control["hit"], control
        if width < 768:
            assert min(control["width"], control["height"]) >= 44, control
    content, available = page.locator(".browser-controls").evaluate(
        "bar => [bar.scrollWidth, bar.clientWidth]"
    )
    assert content <= available + 1

    if width == 393:
        assert 0 < first["top"] <= (443 if section == "archive" else 317.5), first
    if width == 1440 and section == "archive":
        assert 0 < first["top"] <= 527, first
    assert first["title"] >= 14 and first["meta"] >= 12, first


@pytest.mark.parametrize("mode", ["grid", "list"])
def test_archive_card_dates_and_tall_titles(
    motion_page: Page, site_server: str, mode: str
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    if mode == "list":
        page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    page.goto(f"{site_server}/archive/index.html?year=2026")
    page.locator(".subject-row:visible").first.wait_for()
    page.locator("[data-search]").fill("101")
    rows = page.locator(".subject-row:visible")
    page.wait_for_function("""() => [...document.querySelectorAll('.subject-row')]
        .filter(r => r.clientWidth).length === 2""")
    continuing = page.locator('[data-appearance="continuing"].subject-row:visible')
    assert sorted(rows.locator(".subject-row__season").all_inner_texts()) == [
        "2026 夏季", "2026 春季"
    ]
    description = continuing.locator("button").get_attribute("aria-description")
    assert description and "2026 夏季，续播" in description
    facts = continuing.locator(".subject-row__facts").inner_text()
    assert facts == "TV · 12话 · 原创动画"
    # Stress the actual result layout without changing the search or routing model.
    continuing.evaluate("""row => {
      row.querySelector('.subject-row__title').textContent = '长片名'.repeat(20);
      row.querySelector('.subject-row__original').textContent = 'Original'.repeat(50);
      row.querySelector('.subject-row__score small').textContent = '123456';
    }""")
    for width in (360, 393, 852, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 393 if width == 852 else 852})
        page.emulate_media(color_scheme="dark" if width in (360, 852) else "light")
        date = "26-04-02" if width < 768 and mode == "grid" else "2026-04-02"
        assert rows.locator(".subject-row__when").evaluate_all(
            "(nodes, date) => nodes.every(n => n.innerText.includes(date))", date
        )
        metrics = continuing.evaluate("""row => {
          const item = name => row.querySelector('.subject-row__' + name);
          const rect = name => item(name).getBoundingClientRect();
          const text = rect('title');
          const meta = rect('meta');
          const score = rect('score');
          const line = parseFloat(getComputedStyle(item('title')).lineHeight);
          const badge = rect('appearance-badge');
          return {
            width: document.documentElement.scrollWidth,
            lines: Math.round(text.height / line),
            fit: ['meta','when','facts','season'].every(name => {
              const n = item(name);
              return n.clientWidth && n.scrollWidth <= n.clientWidth + 1
                && n.scrollHeight <= n.clientHeight + 1;
            }),
            ordered: text.bottom <= badge.top + 1 && badge.bottom <= meta.top + 1
              && rect('original').right <= badge.left + 1
              && (score.bottom <= text.top + 1 || meta.right <= score.left + 1),
          };
        }""")
        assert metrics == {"width": width, "lines": 2, "fit": True, "ordered": True}
    button = continuing.locator("button")
    button.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        "location.hash === '#bgm-101' && location.search.includes('2026-07')"
    )
    assert button.get_attribute("aria-expanded") == "true"


def test_archive_unrated_continuation_keeps_season_without_cover(
    motion_page: Page, site_server: str, mobile_site: Path
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 360, "height": 800})
    catalog = json.loads((mobile_site / "data/catalog/2026.json").read_bytes())
    for row in catalog["records"]:
        if row["id"] == 101 and row["appearance"] == "continuing":
            row.update(
                air_date="2025-10-02", score=None, rating_count=None,
                episode_count=None, cover=None,
            )
    page.route(
        "**/data/catalog/2026.json",
        lambda route: route.fulfill(json=catalog),
    )
    page.goto(f"{site_server}/archive/index.html?year=2026")
    page.locator(".subject-row:visible").first.wait_for()
    page.locator("[data-search]").fill("101")
    card = page.locator('.subject-row[data-appearance="continuing"]:visible')
    card.wait_for()
    for mode, date in (("grid", "25-10-02"), ("list", "2025-10-02")):
        page.locator(f"button[data-view-mode={mode}]").click()
        assert card.locator(".subject-row__cover--missing").is_visible()
        assert card.locator(".subject-row__score").is_hidden()
        assert card.locator(".subject-row__facts").inner_text() == "TV · 原创动画"
        assert date in card.locator(".subject-row__when").inner_text()
        assert card.locator(".subject-row__season").inner_text() == "2026 夏季"
        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    card.locator(".subject-row__season").click()
    page.wait_for_function("location.hash === '#bgm-101'")
