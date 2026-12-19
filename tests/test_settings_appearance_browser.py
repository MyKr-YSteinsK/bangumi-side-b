"""Phone display choices and native links into a still-loading settings page."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server
from tests.test_pwa_browser import _wait_for_pwa_startup_queue_quiescent
from tests.test_pwa_browser import pwa_server as pwa_server
from tests.test_pwa_browser import pwa_site as pwa_site
from tests.test_settings_recovery_browser import HOLD

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture
def phone(motion_browser: Browser) -> Iterator[Page]:
    page = phone_page(motion_browser, 393, 852, 100, allow_workers=True)
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        yield page
    finally:
        page.context.close()
    assert not errors


def _paint(page: Page) -> None:
    page.evaluate(
        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


def _position_choices(page: Page) -> list[dict]:
    # Mobile Chromium can widen innerWidth to match overflowing content.
    assert page.viewport_size
    result = page.evaluate("""width => {
      const rect = node => node.getBoundingClientRect();
      const group = rect(document.querySelector('.theme-picker'));
      const inset = side => parseFloat(getComputedStyle(document.documentElement)
          .getPropertyValue('--safe-area-'+side));
      const buttons = Array.from(document.querySelectorAll('[data-theme-choice]'));
      const visibleWidth = Math.min(visualViewport.width, width);
      const selections = buttons.map(n => {
        const r = rect(n);
        const label = document.createRange();
        label.selectNodeContents(n.lastChild);
        const t = label.getBoundingClientRect();
        const x = r.x+r.width/2, y = r.y+r.height/2;
        return {
          key: n.dataset.themeChoice, x, y,
          fits: r.left >= group.left-1 && r.right <= group.right+1
            && r.left >= inset('left')-1 && r.right <= visibleWidth-inset('right')+1
            && r.top >= inset('top')-1
            && r.bottom <= visualViewport.height-inset('bottom')+1
            && r.width >= 44 && r.height >= 44
            && n.contains(document.elementFromPoint(x,y))
            && t.left >= r.left-1 && t.right <= r.right+1
            && t.top >= r.top-1 && t.bottom <= r.bottom+1
            && label.getClientRects().length === 1
        };
      });
      return {over: document.documentElement.scrollWidth-width, selections};
    }""", page.viewport_size["width"])
    assert result["over"] <= 1
    buttons = result["selections"]
    assert [b["key"] for b in buttons] == ["system", "light", "dark"]
    assert all(b["fits"] for b in buttons), buttons
    return buttons


def test_display_choices_stay_in_reach_on_rotation_and_enlargement(
    phone: Page, pwa_server: str,
) -> None:
    phone.goto(f"{pwa_server}/settings/index.html")
    _wait_for_pwa_startup_queue_quiescent(phone)
    expect(phone.locator(".queue-status[data-empty]")).to_be_visible()
    first = phone.locator("[data-quarter-action]").first
    for width, height in (
        (393, 852), (852, 393), (852, 325), (480, 295), (320, 640), (393, 852),
    ):
        phone.set_viewport_size({"width": width, "height": height})
        for scale in (100, 150, 175, 200):
            phone.evaluate("z=>document.documentElement.style.fontSize=z+'%'", scale)
            _paint(phone)
            placed = _position_choices(phone)
            if scale == 100 and width in (393, 852):
                expect(first).to_be_in_viewport(ratio=1)
                assert first.evaluate("""n=>n.getBoundingClientRect().bottom <=
                    visualViewport.height-
                    parseFloat(getComputedStyle(document.documentElement)
                        .getPropertyValue('--safe-area-bottom'))+1""")
            if scale not in (100, 200):
                continue
            for button in reversed(placed):
                phone.touchscreen.tap(button["x"], button["y"])
                selected = phone.locator('.theme-picker [aria-pressed="true"]')
                expect(selected).to_have_attribute("data-theme-choice", button["key"])
                expect(selected.locator(".theme-check")).to_be_visible()
                assert _position_choices(phone) == placed
    assert phone.evaluate("scrollX === 0 && scrollY === 0")
    assert phone.locator(".theme-picker").evaluate(
        "p=>!p.getAnimations({subtree:true}).length"
    )


def _at_heading(page: Page, target: str, top: int) -> None:
    page.wait_for_url(f"**/settings/index.html#settings-{target}-title")
    heading = page.locator(f"#settings-{target}-title")
    expect(heading).to_be_in_viewport(ratio=1)
    _paint(page)
    y = heading.evaluate("n=>n.getBoundingClientRect().top")
    assert y == pytest.approx(top, abs=2)


@pytest.mark.parametrize(
    ("width", "height", "scale"), [(393, 852, 100), (393, 852, 200), (852, 325, 100)]
)
@pytest.mark.parametrize(
    ("target", "title"), [("app", "关于"), ("changelog", "更新日志")]
)
def test_link_stays_below_inset_when_catalog_arrives(
    motion_browser: Browser, site_server: str, width: int, height: int, scale: int,
    target: str, title: str,
) -> None:
    phone = phone_page(motion_browser, width, height, scale)
    phone.set_default_timeout(15000)
    try:
        phone.add_init_script(HOLD)
        phone.goto(f"{site_server}/2026-07/index.html")
        phone.locator("[data-mobile-menu-toggle]").tap()
        phone.locator("[data-mobile-menu]").get_by_role("link", name=title).tap()
        top = 75 if width == 393 else 16
        phone.wait_for_url(f"**/settings/index.html#settings-{target}-title")
        phone.wait_for_function("reads.length===1")
        _at_heading(phone, target, top)
        phone.evaluate("reads.shift()('ok')")
        expect(phone.locator("[data-offline-quarter]").first).to_be_visible()
        _at_heading(phone, target, top)
        phone.go_back()
        phone.wait_for_url("**/2026-07/index.html")
    finally:
        phone.context.close()


def test_reader_can_scroll_away_and_choose_another_heading(
    motion_browser: Browser, site_server: str,
) -> None:
    phone = phone_page(motion_browser, 393, 852, 100)
    phone.set_default_timeout(15000)
    try:
        phone.add_init_script(HOLD)
        phone.goto(f"{site_server}/settings/index.html#settings-changelog-title")
        phone.wait_for_function("reads.length===1")
        _at_heading(phone, "changelog", 75)
        phone.evaluate("scrollTo(0,0)")
        _paint(phone)
        phone.evaluate("reads.shift()('ok')")
        expect(phone.locator("[data-offline-quarter]").first).to_be_visible()
        _paint(phone)
        assert phone.evaluate("scrollY") == 0
        phone.locator("[data-mobile-menu-toggle]").tap()
        phone.locator("[data-mobile-menu]").get_by_role("link", name="关于").tap()
        _at_heading(phone, "app", 75)
        phone.evaluate("scrollBy(0,130)")
        _paint(phone)
        position = phone.evaluate("scrollY")
        phone.go_back()
        phone.wait_for_url("**/settings/index.html#settings-changelog-title")
        phone.go_forward()
        phone.wait_for_url("**/settings/index.html#settings-app-title")
        _paint(phone)
        assert phone.evaluate("scrollY") == pytest.approx(position, abs=2)

        # An explicit move to another control must also end alignment.
        phone.keyboard.press("Home")
        phone.locator('[data-theme-choice="dark"]').press("Space")
        expect(phone.locator('[data-theme-choice="dark"]')).to_be_focused()
        phone.evaluate("document.querySelector('.appearance').style.marginTop='40px'")
        _paint(phone)
        expect(phone.locator(".theme-picker")).to_be_in_viewport(ratio=1)
    finally:
        phone.context.close()


def test_same_page_link_survives_pending_index_and_reader_scroll(
    motion_browser: Browser, site_server: str,
) -> None:
    phone = phone_page(motion_browser, 852, 325, 100)
    try:
        phone.add_init_script(HOLD)
        phone.goto(f"{site_server}/settings/index.html")
        phone.wait_for_function("reads.length===1")
        phone.locator("[data-mobile-menu-toggle]").tap()
        phone.locator("[data-mobile-menu]").get_by_role("link", name="更新日志").tap()
        _at_heading(phone, "changelog", 16)
        phone.evaluate("reads.shift()('ok')")
        expect(phone.locator("[data-offline-quarter]").first).to_be_visible()
        _at_heading(phone, "changelog", 16)

        # ResizeObserver must not drag someone back up to the start of the log.
        phone.evaluate("scrollBy(0,160)")
        _paint(phone)
        phone.evaluate("document.querySelector('.appearance').style.height='120px'")
        _paint(phone)
        y = phone.locator("#settings-changelog-title").evaluate(
            "n=>n.getBoundingClientRect().top"
        )
        assert y < 0
    finally:
        phone.context.close()
