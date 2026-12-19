"""Exercise update presentation separately from the real worker in test_pwa_browser."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

SIGNALS = """
const worker = new EventTarget();
const registration = new EventTarget();
const installing = new EventTarget();
window.activations = 0;
worker.controller = {
  postMessage(message, ports) {
    if (message.type === 'CHECK_QUARTER_FRESHNESS') {
      window.answer = updated => ports[0].postMessage({
        ok:true, result:{updated, data_revision:"b".repeat(64)}
      });
    }
  }
};
worker.register = async url => {
  registration.active = {scriptURL: String(url)};
  return registration;
};
window.publishApp = () => {
  registration.installing = installing;
  registration.dispatchEvent(new Event("updatefound"));
  registration.waiting = {postMessage(data) {
    if (data.type === 'SKIP_WAITING') activations++;
  }};
  installing.dispatchEvent(new Event("statechange"));
};
Object.defineProperty(navigator, 'serviceWorker', {value:worker, configurable:true});
"""
TOGGLE = "[data-update-toggle]"
DIALOG = "[data-update-dialog]"


@pytest.fixture
def tab(motion_browser: Browser) -> Iterator[Page]:
    page = motion_browser.new_page(
        viewport={"width": 360, "height": 800},
        has_touch=True,
        color_scheme="dark",
        reduced_motion="reduce",
    )
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script(SIGNALS)
    try:
        yield page
    finally:
        page.context.close()
    assert not errors


def hit(page: Page, selector: str) -> None:
    target = page.locator(selector)
    target.scroll_into_view_if_needed()
    assert target.evaluate("""el => {
      const r = el.getBoundingClientRect();
      return Math.min(r.width,r.height)>=44 && r.left>=0 && r.right<=innerWidth+0.5
        && el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
        && document.documentElement.scrollWidth <= innerWidth;
    }""")


@pytest.mark.parametrize(
    "width,height,percent", [
        (320, 740, 200), (360, 800, 100), (360, 800, 125),
        (393, 852, 100), (393, 852, 150), (393, 852, 200),
        (852, 393, 100), (1024, 768, 100), (1280, 820, 100),
    ],
)
def test_delayed_updates_do_not_cover_header_or_move_search(
    tab: Page, site_server: str, width: int, height: int, percent: int,
) -> None:
    tab.set_viewport_size({"width": width, "height": height})
    tab.add_init_script(
        "document.addEventListener('DOMContentLoaded', () => "
        f"document.documentElement.style.fontSize='{percent}%')"
    )
    if width >= 768:
        tab.emulate_media(color_scheme="light", reduced_motion="no-preference")
    tab.goto(f"{site_server}/2026-07/index.html")
    tab.wait_for_function("!!window.answer")
    assert tab.locator("[data-pwa-update-notice]").is_hidden()
    search = tab.locator("[data-search]")
    search.focus()
    before = tab.evaluate(
        "[scrollY,history.length,document.querySelector('main').offsetTop]"
    )
    tab.evaluate("answer(true);publishApp()")
    tab.wait_for_function(
        "!document.querySelector('[data-quarter-online-update]').hidden"
    )
    assert (
        tab.evaluate(
            "[scrollY,history.length,document.querySelector('main').offsetTop]"
        )
        == before
    )
    expect(search).to_be_focused()
    assert tab.evaluate("""() => {
      const notice = document.querySelector('[data-pwa-update-notice]')
        .getBoundingClientRect();
      return ['.brand','.site-nav','.mobile-menu-toggle','main'].every(s=>{
        const r=document.querySelector(s).getBoundingClientRect();
        return !r.width || r.right<=notice.left || r.left>=notice.right ||
          r.bottom<=notice.top || r.top>=notice.bottom;
      });
    }""")
    if width < 768:
        expect(tab.get_by_role("link", name="Bangumi Side B")).to_be_visible()
        assert tab.locator("[data-update-label]").evaluate("""el => {
          const text = new Range();
          text.selectNodeContents(el);
          const tops = [...text.getClientRects()].map(rect => rect.top);
          return Math.max(...tops) - Math.min(...tops) < 2;
        }""")
        hit(tab, ".brand")
    hit(tab, TOGGLE)
    toggle = tab.locator(TOGGLE)
    if width < 768:
        toggle.tap()
    else:
        toggle.press("Enter")
    expect(tab.locator(DIALOG)).to_be_visible()
    tab.locator("[data-quarter-update-status]").evaluate(
        "el=>el.textContent='线上内容暂时无法验证，仍在使用已保存的资料。'.repeat(12)"
    )
    for control in (
        "[data-pwa-refresh]",
        "[data-quarter-refresh]",
        "[data-update-close]",
    ):
        hit(tab, control)
    tab.keyboard.press("Escape")
    expect(toggle).to_be_focused()
    expect(tab.locator(DIALOG)).to_be_hidden()
    assert tab.evaluate("activations") == 0


@pytest.mark.parametrize("page", ["archive", "settings", "2026-07"])
def test_app_action_is_explicit_and_single(
    tab: Page, site_server: str, page: str
) -> None:
    tab.goto(f"{site_server}/{page}/index.html")
    tab.wait_for_function("BsbPwa.capabilityState()==='ready'")
    tab.evaluate("publishApp()")
    expect(tab.locator(TOGGLE)).to_be_visible(timeout=1500)
    tab.locator(TOGGLE).press("Enter")
    expect(tab.locator("[data-quarter-refresh]")).to_be_hidden()
    hit(tab, "[data-pwa-refresh]")
    assert tab.evaluate("activations") == 0
    tab.locator("[data-pwa-refresh]").evaluate("el=>{el.click();el.click()}")
    assert tab.evaluate("activations") == 1


@pytest.mark.parametrize("layer", ["menu", "detail"])
def test_late_quarter_notice_leaves_open_layer_alone(
    tab: Page, site_server: str, layer: str
) -> None:
    tab.goto(f"{site_server}/2026-07/index.html")
    tab.wait_for_function("!!window.answer")
    if layer == "menu":
        tab.locator("[data-mobile-menu-toggle]").tap()
        active = tab.locator("[data-mobile-menu] a").first
    else:
        tab.locator("[data-open-subject]").first.click()
        active = tab.locator("[data-detail-close]").first
    active.focus()
    tab.evaluate("answer(true)")
    tab.wait_for_function(
        "!document.querySelector('[data-quarter-online-update]').hidden"
    )
    expect(active).to_be_focused()
    expect(active).to_be_visible()
    tab.keyboard.press("Escape")
    expect(tab.locator(TOGGLE)).to_be_visible(timeout=1500)
    tab.locator(TOGGLE).press("Enter")
    expect(tab.locator("[data-pwa-refresh]")).to_be_hidden()
    hit(tab, "[data-quarter-refresh]")
    tab.locator("[data-update-close]").tap()
    expect(tab.locator(TOGGLE)).to_be_focused()
