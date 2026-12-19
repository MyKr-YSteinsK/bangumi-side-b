"""The offline library shares the running task and keeps actions in reach."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.test_mobile_menu_browser import phone as phone
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_pwa_browser import (
    _wait_for_pwa_startup_queue_quiescent,
    _wait_for_queue,
    serve_pwa,
)
from tests.test_pwa_browser import pwa_server as pwa_server
from tests.test_pwa_browser import pwa_site as pwa_site

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

JULY = '[data-offline-quarter="2026-07"]'
APRIL = '[data-offline-quarter="2026-04"]'
BUTTON = "[data-quarter-action]"
MENU = "[data-quarter-menu]"


def _open(page: Page, server: str) -> None:
    page.goto(f"{server}/settings/index.html", wait_until="domcontentloaded")
    _wait_for_pwa_startup_queue_quiescent(page)
    expect(page.locator(JULY + " " + BUTTON)).to_be_enabled()


def _frames(page: Page) -> None:
    page.evaluate(
        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


def _tap_at_edge(page: Page, button: Locator, upper: bool) -> None:
    button.evaluate("""(n, upper) => {
      const r = n.getBoundingClientRect();
      const safe = k => parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue('--safe-area-' + k));
      const y = upper ? safe('top') + 10
        : visualViewport.height - safe('bottom') - r.height - 10;
      scrollTo({top: scrollY + r.top - y, behavior: 'instant'});
    }""", upper)
    _frames(page)
    rect = button.bounding_box()
    assert rect and min(rect["width"], rect["height"]) >= 44
    page.touchscreen.tap(
        rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
    )


def _fits(page: Page, menu: Locator) -> None:
    expect(menu).to_be_visible()
    _frames(page)
    assert menu.evaluate("""m => {
      const root = document.documentElement;
      const safe = k => parseFloat(getComputedStyle(root)
        .getPropertyValue('--safe-area-' + k));
      const r = m.getBoundingClientRect();
      const buttons = [...m.querySelectorAll("button,a")];
      return r.top >= safe('top') - 1 && r.left >= safe('left') - 1
        && r.bottom <= visualViewport.height - safe('bottom') + 1
        && r.right <= visualViewport.width - safe('right') + 1
        && root.scrollWidth <= innerWidth + 1
        && m.scrollHeight <= m.clientHeight + 1 && buttons.length === 3
        && buttons.every(n => {
          const {x, y, width, height} = n.getBoundingClientRect();
          return Math.min(width, height) >= 44 && n.scrollWidth <= n.clientWidth + 1
            && n.contains(document.elementFromPoint(x + width / 2, y + height / 2));
        });
    }"""), (page.viewport_size, menu.bounding_box())


@pytest.mark.parametrize("fallback", [False, True])
def test_saved_season_menu_fits_and_discloses_one_group(
    phone: Page, pwa_server: str, fallback: bool,
) -> None:
    if fallback:
        phone.add_init_script(
            "HTMLElement.prototype.showPopover = HTMLElement.prototype.hidePopover"
            " = undefined;"
        )
    _open(phone, pwa_server)
    phone.evaluate("BsbPwa.enqueue(['2026-07', '2026-04'])")
    _wait_for_queue(phone, 2)
    expect(phone.locator(MENU)).to_have_count(2)
    july, april = phone.locator(JULY), phone.locator(APRIL)
    trigger, other = july.locator(BUTTON), april.locator(BUTTON)
    menu = july.locator(MENU)
    for width, height, scale in [
        (393, 852, 100), (852, 393, 100), (852, 325, 100),
        (852, 325, 200), (320, 640, 200), (393, 852, 200),
    ]:
        phone.set_viewport_size({"width": width, "height": height})
        phone.evaluate("s => document.documentElement.style.fontSize = s+'%'", scale)
        _frames(phone)
        for upper in (True, False):
            _tap_at_edge(phone, trigger, upper)
            _fits(phone, menu)
            expect(trigger).to_have_attribute("aria-expanded", "true")
            phone.keyboard.press("Escape")
            expect(trigger).to_be_focused()
            expect(menu).to_be_hidden()

    phone.evaluate("document.documentElement.style.fontSize='100%';scrollTo(0,180)")
    trigger.tap()
    phone.locator("#settings-offline-title").tap()
    expect(menu).to_be_hidden()
    trigger.press("Enter")
    for control in ("a", "[data-quarter-check]", "[data-quarter-remove]"):
        phone.keyboard.press("Tab")
        expect(menu.locator(control)).to_be_focused()
    other.focus()
    expect(menu).to_be_hidden()
    other.press("Enter")
    expect(phone.locator(MENU + ":visible")).to_have_count(1)
    other.tap()
    expect(april.locator(MENU)).to_be_hidden()
    trigger.tap()
    phone.set_viewport_size({"width": 852, "height": 393})
    _fits(phone, menu)


@pytest.mark.parametrize("cancel", [False, True])
def test_running_row_opens_controls_and_never_enqueues_twice(
    phone: Page, pwa_server: str, cancel: bool,
) -> None:
    phone.add_init_script("""
      const original = window.fetch.bind(window);
      window.fetch = async (...args) => {
        if (String(args[0]).includes("/covers/101.webp") && !window.releaseCover)
          await new Promise(resolve => window.releaseCover = resolve);
        return original(...args);
      };
    """)
    _open(phone, pwa_server)
    row = phone.locator(JULY)
    row.locator(BUTTON).tap()
    phone.wait_for_function("typeof window.releaseCover === 'function'")
    expect(row).to_contain_text("下载中")
    expect(row.locator("button")).to_have_count(0)
    phone.locator("[data-queue-pause]").tap()
    expect(row).to_contain_text("已暂停")
    # Already requested resources may finish while paused. Read both
    # indicators in one turn so we compare the very same progress event.
    phone.wait_for_function("""() => {
      const percent = document.querySelector("[data-queue-progress] b")?.innerText;
      const row = document.querySelector('[data-offline-quarter="2026-07"]');
      return percent && row.innerText.includes("已暂停 · " + percent);
    }""")
    row.get_by_role("link", name="查看任务").tap()
    heading = phone.locator("#settings-queue-title")
    expect(heading).to_be_focused()
    expect(heading).to_be_in_viewport(ratio=1)
    assert heading.evaluate("n => n.getBoundingClientRect().top >= 59")
    assert phone.evaluate("BsbPwa.currentQueue().then(q => q.state)") == "paused"
    if cancel:
        phone.locator("[data-queue-cancel]").tap()
        expect(row).to_contain_text("下载未完成")
        expect(row.locator(BUTTON)).to_have_text("继续")
        expect(row.locator("[data-quarter-remove]")).to_be_visible()
        phone.evaluate("releaseCover()")
        row.locator(BUTTON).press("Enter")
    else:
        phone.evaluate("releaseCover()")
        phone.locator("[data-queue-resume]").tap()
    _wait_for_queue(phone, 1)
    expect(row).to_contain_text("已下载")
    expect(row.locator("[data-task-link]")).to_have_count(0)
    expect(row.locator(".offline-quarter__info")).to_have_attribute(
        "href", "../2026-07/index.html"
    )


def test_waiting_network_and_saved_season_check_and_remove(
    phone: Page, pwa_server: str,
) -> None:
    phone.add_init_script("""
      const onlineFetch = window.fetch.bind(window);
      window.fetch = (...args) => {
        if (window.breakCheck && String(args[0]).endsWith("offline-v2/2026-07.json"))
          return Promise.resolve(new Response(null, {status:503}));
        return onlineFetch(...args);
      };
    """)
    _open(phone, pwa_server)
    row, other = phone.locator(JULY), phone.locator(APRIL)
    phone.context.set_offline(True)
    phone.wait_for_function("!navigator.onLine")
    # A real queue can precede its first manifest. Offline the public index
    # disappears. The queued season must remain available from local state.
    phone.evaluate("BsbPwa.enqueue(['2026-07'])")
    expect(row).to_contain_text("等待网络")
    expect(row.locator("button")).to_have_count(0)
    expect(other).to_have_count(0)
    phone.context.set_offline(False)
    _wait_for_queue(phone, 1)
    expect(row).to_contain_text("已下载")
    trigger = row.locator(BUTTON)
    status = row.locator("small[role=status]")
    for failing, text in [(True, "未能检查"), (False, "已是最新")]:
        phone.evaluate("value => window.breakCheck = value", failing)
        trigger.press("Enter")
        row.locator("[data-quarter-check]").press("Enter")
        expect(status).to_contain_text(text)
        expect(trigger).to_be_focused()
    phone.context.set_offline(True)
    phone.wait_for_function("!navigator.onLine")
    trigger.tap()
    row.locator("[data-quarter-check]").tap()
    expect(status).to_contain_text("联网后")
    expect(row.locator(".offline-quarter__info[href]")).to_be_visible()
    trigger.press("Enter")
    remove = row.locator("[data-quarter-remove]")
    phone.once("dialog", lambda dialog: dialog.dismiss())
    remove.press("Enter")
    expect(row).to_contain_text("已下载")
    expect(remove).to_be_visible()
    phone.once("dialog", lambda dialog: dialog.accept())
    remove.press("Enter")
    expect(row).to_have_count(0)
    expect(phone.locator("#settings-offline-title")).to_be_focused()
    phone.context.set_offline(False)
    expect(trigger).to_have_text("下载")
    expect(row.locator(".offline-quarter__info[href]")).to_have_count(0)
    expect(status).to_be_hidden()


def test_cancel_after_verification_preserves_committed_package(
    phone: Page, pwa_site: Path,
) -> None:
    # Force the opposite ordering from cancellation during the cover fetch.
    # The final metadata write is already in flight when cancellation arrives.
    phone.add_init_script("""
      const save = Cache.prototype.put;
      Cache.prototype.put = async function(request, response) {
        if (request.url?.endsWith("/quarters/2026-07.json")
            && (await response.clone().json()).status === "COMPLETE"
            && !window.commitSaved) {
          await new Promise(resolve => window.commitSaved = resolve);
        }
        return save.call(this, request, response);
      };
    """)
    with serve_pwa(pwa_site) as server:
        _open(phone, server)
        phone.wait_for_function("!!navigator.serviceWorker.controller")
        row = phone.locator(JULY)
        row.locator(BUTTON).tap()
        phone.wait_for_function("typeof window.commitSaved === 'function'")
        phone.locator("[data-queue-cancel]").tap()
        task = phone.locator("[data-queue-progress]")
        # The queue mutation waits for this quarter transaction to finish.
        state = phone.evaluate("BsbPwa.currentQueue().then(q => q.state)")
        assert state == "downloading"
        phone.evaluate("commitSaved()")
        expect(row).to_contain_text("已下载")
        expect(row.locator("[data-task-link]")).to_have_count(0)
        expect(task).to_contain_text("已取消")
        assert "完成 0 / 1" not in task.inner_text()
        phone.context.set_offline(True)
        expect(phone.locator("[data-settings-index]")).to_contain_text("当前离线")
        verified = phone.evaluate(
            "BsbPwa.readActiveQuarterData('2026-07').then(data => data.status)"
        )
        assert verified == "COMPLETE"

    # Emulated offline navigation on Windows WebKit can fail before reaching
    # the worker. Stop the HTTP server itself for both engines instead.
    phone.context.set_offline(False)
    row.locator(".offline-quarter__info").tap()
    expect(phone.locator('[data-subject-id="101"]').first).to_be_visible()
