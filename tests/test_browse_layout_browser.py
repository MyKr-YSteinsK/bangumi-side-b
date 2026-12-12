"""Check both browse toolbars on one generated site, including short viewports."""

from __future__ import annotations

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
    assert first["title"] >= 14 and first["meta"] >= 11, first
