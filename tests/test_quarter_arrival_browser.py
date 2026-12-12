"""A delayed quarter payload must not hide or reanimate static cards."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_unified_site_browser import _archive_catalog_server, _catalog_gate

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.mark.parametrize("via_next", [False, True], ids=["direct", "next"])
@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_static_cards_stay_visible_across_late_quarter_data(
    motion_page: Page, mobile_site: Path, via_next: bool, motion: str
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion=motion)
    if via_next:
        page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    # Observe both the CSS stagger on the button and WAAPI on the row.
    page.add_init_script("""(() => {
      window.starts = 0;
      document.addEventListener("animationstart", event => {
        if (event.target.closest(".subject-row")) window.starts++;
      });
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (this.closest(".subject-row")) window.starts++;
        return animate.apply(this, args);
      };
    })()""")
    gate = _catalog_gate()
    requested, release = gate["requested"], gate["release"]
    assert isinstance(requested, threading.Event)
    assert isinstance(release, threading.Event)
    with _archive_catalog_server(mobile_site, {"quarter:2026-07": [gate]}) as site:
        if via_next:
            page.goto(f"{site}/2026-04/index.html")
            expect(page.locator("html")).to_have_attribute(
                "data-browse-hydrated", "true"
            )
            page.locator("[data-quarter-next]").click()
        else:
            page.goto(f"{site}/2026-07/index.html", wait_until="domcontentloaded")
        expect(page).to_have_url(f"{site}/2026-07/index.html")
        assert requested.wait(timeout=10)
        page.wait_for_function("""() => {
          const rows = document.querySelector('[data-list-section="tv"]');
          return rows?.querySelector('.subject-row') &&
            !rows.getAnimations({subtree: true}).some(a =>
              a.pending || a.playState === 'running'
            );
        }""")
        page.evaluate("""async () => {
          const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
          await frame();
          await frame();
          const rows = [...document.querySelectorAll(
            '[data-list-section="tv"] .subject-row'
          )].filter(row => row.getBoundingClientRect().top < innerHeight);
          const cards = rows.map(row => [row, row.querySelector('button')]);
          const probe = window.arrival = {
            starts: window.starts, cards: rows.length, frames: 0,
            minOpacity: 1, stable: true, ready: false,
          };
          const opacity = node => Number(getComputedStyle(node).opacity);
          const sample = () => {
            for (const [row, button] of cards) {
              const visible = opacity(row) * opacity(button);
              probe.minOpacity = Math.min(probe.minOpacity, visible);
              if (!row.isConnected || !row.contains(button)
                  || !button.getClientRects().length) {
                probe.stable = false;
              }
            }
            if (document.documentElement.dataset.browseHydrated === 'true') {
              if (++probe.frames >= 5) {
                probe.replays = window.starts - probe.starts;
                probe.ready = true;
                return;
              }
            }
            requestAnimationFrame(sample);
          };
          sample();
        }""")
        assert page.locator("html").get_attribute("data-browse-hydrated") is None
        release.set()
        page.wait_for_function("window.arrival.ready")
        result = page.evaluate("window.arrival")
        assert result["cards"] > 0 and result["stable"], result
        assert result["minOpacity"] == 1 and result["replays"] == 0, result
        if motion == "reduce":
            assert result["starts"] == 0
        else:
            assert 0 < result["starts"] <= 10, result
        assert page.evaluate("sessionStorage.getItem('bsb-quarter-motion')") is None
        expect(page.locator("main")).to_have_attribute(
            "data-view-mode", "list" if via_next else "grid"
        )
