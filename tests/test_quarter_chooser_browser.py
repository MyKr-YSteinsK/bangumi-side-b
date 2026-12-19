"""Season navigation on a phone and the anchored desktop chooser."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect

from bgm_side_b.build.site_builder import _quarter_navigation
from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture
def phone(motion_browser: Browser) -> Iterator[Page]:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        yield page
    finally:
        page.context.close()


def _open(page: Page, site: str) -> None:
    page.goto(
        f"{site}/2026-07/index.html", wait_until="domcontentloaded", timeout=20000
    )
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    expect(page.locator(".subject-row:visible").first).to_be_visible()


def _directory(page: Page, root: Path, labels: tuple[str, ...]) -> None:
    html = (root / "2026-07/index.html").read_text(encoding="utf8")
    body, count = re.subn(
        r'<nav class="quarter-nav".*?</nav>',
        _quarter_navigation("2026-07", labels),
        html,
        flags=re.S,
    )
    assert count == 1
    page.route(
        "**/2026-07/index.html",
        lambda r: r.fulfill(content_type="text/html", body=body),
    )


def _fits(page: Page, selector: str) -> None:
    target = page.locator(selector)
    expect(target).to_be_visible()
    assert target.evaluate("""n => {
      const r = n.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
      return n.contains(hit) && r.width >= 44 && r.height >= 44
          && r.top >= -1 && r.bottom <= innerHeight+1
          && r.left >= -1 && r.right <= innerWidth+1;
    }"""), (page.viewport_size, target.bounding_box())


def test_chooser_native_links_and_history(phone: Page, site_server: str) -> None:
    _open(phone, site_server)
    trigger = phone.locator("[data-quarter-selector]")
    sheet = phone.get_by_role("dialog", name="选择季度")
    trigger.tap()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(sheet).to_be_visible()
    selected = sheet.get_by_role("link", name="2026 夏季，7 月至 9 月")
    expect(selected).to_be_focused()
    expect(selected).to_have_attribute("aria-current", "page")
    expect(sheet.locator("[aria-current]")).to_have_count(1)
    disabled = sheet.locator('[data-quarter-option="2026-01"]')
    expect(disabled).to_contain_text("暂无")
    assert disabled.get_attribute("href") is None
    assert disabled.get_attribute("aria-disabled") == "true"
    spring = sheet.get_by_role("link", name="2026 春季，4 月至 6 月")
    expect(spring).to_have_attribute("href", "../2026-04/index.html")
    spring.press("Enter")
    phone.wait_for_url("**/2026-04/index.html")
    phone.go_back()
    phone.wait_for_url("**/2026-07/index.html")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(sheet).to_be_hidden()


def test_chooser_dismissal_keeps_the_intended_target(
    phone: Page, site_server: str,
) -> None:
    _open(phone, site_server)
    trigger = phone.locator("[data-quarter-selector]")
    sheet = phone.locator("[data-quarter-sheet]")
    for method in ("toggle", "close", "escape", "blank", "focus", "tab"):
        trigger.tap()
        expect(sheet).to_be_visible()
        if method == "toggle":
            trigger.tap()
        elif method == "close":
            sheet.get_by_role("button", name="关闭季度选择").tap()
        elif method == "escape":
            phone.keyboard.press("Escape")
        elif method == "blank":
            phone.touchscreen.tap(2, 2)
        elif method == "focus":
            phone.locator("[data-search]").focus()
            expect(phone.locator("[data-search]")).to_be_focused()
        else:
            sheet.locator("a").last.focus()
            phone.keyboard.press("Tab")
            assert phone.evaluate(
                "!document.activeElement.closest('[data-quarter-sheet]')"
            )
        expect(sheet).to_be_hidden()
        expect(trigger).to_have_attribute("aria-expanded", "false")
        if method in ("close", "escape", "toggle"):
            expect(trigger).to_be_focused()

    for button, panel in [
        ("sort-toggle", "sort-popover"),
        ("mobile-menu-toggle", "mobile-menu"),
        ("filter-toggle", "filter-panel"),
    ]:
        trigger.tap()
        phone.locator(f"[data-{button}]").tap()
        expect(sheet).to_be_hidden()
        expect(phone.locator(f"[data-{panel}]")).to_be_visible()
        phone.keyboard.press("Escape")
        expect(phone.locator(f"[data-{panel}]")).to_be_hidden()


@pytest.mark.parametrize("scale", [100, 200])
def test_chooser_season_targets_through_rotation(
    phone: Page, site_server: str, mobile_site: Path, scale: int,
) -> None:
    labels = tuple(
        f"{year}-{month:02}" for year in (2025, 2026) for month in (1, 4, 7, 10)
    )
    _directory(phone, mobile_site, labels)
    phone.emulate_media(color_scheme="dark" if scale == 200 else "light")
    _open(phone, site_server)
    phone.evaluate("z => document.documentElement.style.fontSize = z+'%'", scale)
    phone.locator("[data-quarter-selector]").tap()
    sheet = phone.locator("[data-quarter-sheet]")
    expect(sheet.locator("a")).to_have_count(8)
    for width, height in ((393, 852), (852, 393), (852, 325), (393, 852)):
        phone.set_viewport_size({"width": width, "height": height})
        _frames(phone)
        _fits(phone, "[data-quarter-sheet-close]")
        for key in labels:
            _fits(phone, f'[data-quarter-option="{key}"]')
        assert sheet.evaluate("""s => {
          const h = s.querySelector(".quarter-sheet__head").getBoundingClientRect();
          const safe = name => parseFloat(getComputedStyle(document.documentElement)
              .getPropertyValue('--safe-area-' + name));
          return s.scrollWidth <= s.clientWidth+1 && h.top >= safe('top')-1
              && document.documentElement.scrollWidth <= innerWidth + 1
              && [...s.querySelectorAll("a")].every(a => {
                const r = a.getBoundingClientRect();
                return r.left >= safe('left')-1 && r.right <= innerWidth-safe('right')+1
                    && r.top >= h.bottom-1 && r.bottom <= innerHeight-safe('bottom')+1
                    && a.innerText.includes('季') && a.innerText.includes('月')
                    && a.scrollWidth <= a.clientWidth + 1;
              });
        }"""), (width, height, scale)
    assert phone.evaluate("scrollY") == 0
    assert sheet.evaluate("s => !s.getAnimations({subtree:true}).length")


def test_chooser_resizes_across_anchored_and_phone_layouts(
    phone: Page, site_server: str, mobile_site: Path,
) -> None:
    _directory(phone, mobile_site, tuple(
        f"{y}-{m:02}" for y in range(2024, 2031) for m in (1, 4, 7, 10)
    ))
    errors: list[str] = []
    phone.on("pageerror", lambda exc: errors.append(str(exc)))
    _open(phone, site_server)
    trigger = phone.locator("[data-quarter-selector]")
    sheet = phone.locator("[data-quarter-sheet]")
    trigger.tap()
    chosen = '[data-quarter-option="2026-07"]'
    for width, height, scale in (
        (852, 325, 125), (980, 509, 150), (980, 509, 175),
        (1440, 900, 100), (480, 295, 200), (393, 852, 100),
    ):
        phone.set_viewport_size({"width": width, "height": height})
        phone.evaluate("s => document.documentElement.style.fontSize = s+'%'", scale)
        _frames(phone)
        expect(phone.locator(chosen)).to_be_focused()
        _fits(phone, chosen)
        _fits(phone, "[data-quarter-sheet-close]")
        assert sheet.evaluate("""s => {
          const rect = n => n.getBoundingClientRect();
          const caption = s.querySelector('[aria-current]').closest(
              '.quarter-sheet__year').querySelector('strong');
          const year = rect(caption);
          return year.top >= rect(s.querySelector('.quarter-sheet__head')).bottom - 1
              && year.bottom <= rect(s).bottom + 1;
        }"""), (width, height, scale)
    assert not errors
    assert sheet.evaluate("s => !s.style.top && !s.style.maxHeight && !s.style.left")
    assert phone.evaluate("scrollY") == 0
    sheet.locator("a").first.focus()
    _frames(phone)
    _fits(phone, '[data-quarter-option="2030-01"]')
    phone.keyboard.press("Escape")
    expect(trigger).to_be_focused()


def _frames(page: Page) -> None:
    page.evaluate(
        "new Promise(r => requestAnimationFrame(()=>requestAnimationFrame(r)))"
    )


@pytest.mark.parametrize(
    "size", [(320, 640), (393, 852), (852, 325), (768, 1024), (1440, 900)]
)
def test_long_directory_opens_on_current_and_keeps_close_in_reach(
    phone: Page, site_server: str, mobile_site: Path, size: tuple[int, int],
) -> None:
    _directory(phone, mobile_site, tuple(
        f"{year}-{month:02}" for year in range(2012, 2036)
        for month in (1, 4, 7, 10) if (year + month) % 7 != 3
    ))
    phone.set_viewport_size({"width": size[0], "height": size[1]})
    phone.emulate_media(reduced_motion="no-preference")
    _open(phone, site_server)
    phone.evaluate("document.documentElement.style.fontSize='200%'")
    trigger = phone.locator("[data-quarter-selector]")
    trigger.evaluate("n => n.scrollIntoView({block: 'center'})")
    _frames(phone)
    trigger.tap()
    sheet = phone.locator("[data-quarter-sheet]")
    phone.wait_for_function("""!document.querySelector('[data-quarter-sheet]')
        .getAnimations().some(a => a.playState === 'running')""")
    _fits(phone, '[data-quarter-option="2026-07"]')
    _fits(phone, "[data-quarter-sheet-close]")
    assert sheet.evaluate("s => s.scrollWidth <= s.clientWidth + 1 && s.scrollTop > 0")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    for edge in ("first", "last"):
        sheet.evaluate(
            "(s, first) => s.scrollTop = first ? 0 : s.scrollHeight", edge == "first"
        )
        _frames(phone)
        option = getattr(sheet.locator("a"), edge)
        key = option.get_attribute("data-quarter-option")
        _fits(phone, f'[data-quarter-option="{key}"]')
        _fits(phone, "[data-quarter-sheet-close]")
    sheet.locator("[data-quarter-sheet-close]").tap()
    expect(trigger).to_be_focused()
    trigger.tap()
    _frames(phone)
    _fits(phone, '[data-quarter-option="2026-07"]')
    phone.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
