"""The phone menu stays usable across rotations and offline state changes."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_pwa_browser import (
    _arm_delayed_manifest,
    _wait_for_pwa_startup_queue_quiescent,
    _wait_for_queue,
)
from tests.test_pwa_browser import delayed_manifest_server as delayed_manifest_server
from tests.test_pwa_browser import pwa_server as pwa_server
from tests.test_pwa_browser import pwa_site as pwa_site

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

_TOGGLE = "[data-mobile-menu-toggle]"
_MENU = "[data-mobile-menu]"
_STATUS = "[data-mobile-quarter-offline-status]"
_ACTIONS = "[data-mobile-quarter-offline-actions]"


@pytest.fixture
def phone(motion_browser: Browser) -> Iterator[Page]:
    page = phone_page(motion_browser, 393, 852, 100, allow_workers=True)
    page.set_default_timeout(20000)
    try:
        yield page
    finally:
        page.context.close()


def _open(page: Page, server: str) -> None:
    page.goto(f"{server}/2026-07/index.html", wait_until="domcontentloaded")
    _wait_for_pwa_startup_queue_quiescent(page)
    page.locator(_TOGGLE).tap()
    expect(page.locator(_MENU)).to_be_visible()
    expect(page.locator(_STATUS)).to_have_text("未下载")


def _frames(page: Page) -> None:
    page.evaluate(
        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


def _fits(page: Page, count: int) -> None:
    menu = page.locator(_MENU)
    expect(menu.locator("a, button")).to_have_count(count)
    assert menu.evaluate("""m => {
      const box = n => n.getBoundingClientRect();
      const r = box(m);
      const t = box(document.querySelector('[data-mobile-menu-toggle]'));
      const root = document.documentElement;
      const inset = side => parseFloat(getComputedStyle(root)
          .getPropertyValue('--safe-area-' + side));
      return r.top >= t.bottom + 4 && r.top <= t.bottom + 14
          && r.left >= inset("left") - 1 && r.right <= innerWidth-inset("right")+1
          && r.bottom <= innerHeight-inset("bottom")+1
          && m.scrollWidth <= m.clientWidth+1 && m.scrollHeight <= m.clientHeight+1
          && root.scrollWidth <= innerWidth + 1 && m.scrollTop === 0
          && [...m.querySelectorAll("a, button")].every(n => {
            const {x, y, width, height} = box(n);
            return width >= 44 && height >= 44 && n.scrollWidth <= n.clientWidth+1
                && n.contains(document.elementFromPoint(x + width/2, y + height/2));
          });
    }"""), (page.viewport_size, menu.bounding_box(), menu.inner_text())


@pytest.mark.parametrize("scale", [100, 200])
def test_all_actions_fit_before_and_after_download_on_rotation(
    phone: Page, pwa_server: str, scale: int,
) -> None:
    phone.emulate_media(color_scheme="light" if scale == 100 else "dark")
    _open(phone, pwa_server)
    phone.evaluate("z => document.documentElement.style.fontSize=z+'%'", scale)
    menu = phone.locator(_MENU)
    for ready in (False, True):
        for w, h in ((393, 852), (852, 393), (852, 325), (320, 640), (393, 852)):
            phone.set_viewport_size({"width": w, "height": h})
            _frames(phone)
            _fits(phone, 5)
        assert menu.evaluate("m => !m.getAnimations({subtree:true}).length")
        if not ready:
            menu.get_by_role("button", name="下载当前季度供离线使用").tap()
            _wait_for_queue(phone, 1)
            expect(phone.locator(_STATUS)).to_have_text("已下载")
    assert phone.evaluate("scrollY") == 0


def test_open_menu_follows_text_scale_without_a_viewport_resize(
    phone: Page, pwa_server: str,
) -> None:
    errors: list[str] = []
    phone.on("pageerror", lambda error: errors.append(str(error)))
    _open(phone, pwa_server)
    for w, h in ((393, 852), (852, 325)):
        phone.set_viewport_size({"width": w, "height": h})
        for scale in (100, 112, 125, 137, 150, 175, 200, 100):
            phone.evaluate("z => document.documentElement.style.fontSize=z+'%'", scale)
            _frames(phone)
            _frames(phone)
            _fits(phone, 5)
    phone.set_viewport_size({"width": 1024, "height": 768})
    expect(phone.locator(_MENU)).to_be_hidden()
    expect(phone.locator(_TOGGLE)).to_have_attribute("aria-expanded", "false")
    expect(phone.locator(".site-nav")).to_be_visible()
    assert not errors


@pytest.mark.parametrize("fallback", [False, True])
def test_menu_keyboard_exit_and_same_page_links(
    phone: Page, pwa_server: str, fallback: bool,
) -> None:
    phone.add_init_script("delete Navigator.prototype.serviceWorker")
    phone.goto(f"{pwa_server}/2026-07/index.html", wait_until="domcontentloaded")
    trigger = phone.locator(_TOGGLE)
    menu = phone.locator(_MENU)
    if fallback:
        menu.evaluate("m => m.removeAttribute('popover')")
    trigger.press("Enter")
    mode = "fallback" if fallback else "popover"
    expect(menu).to_have_attribute("data-menu-mode", mode)
    expect(trigger).to_be_focused()
    expect(phone.locator(_STATUS)).to_contain_text("不支持")
    for label in ("档案", "离线与设置", "更新日志", "关于", "查看离线设置"):
        phone.keyboard.press("Tab")
        expect(menu.get_by_role("link", name=label, exact=True)).to_be_focused()
    phone.keyboard.press("Tab")
    expect(menu).to_be_hidden()
    expect(phone.locator("[data-quarter-selector]")).to_be_focused()
    trigger.tap()
    phone.locator("[data-search]").focus()
    expect(menu).to_be_hidden()
    expect(phone.locator("[data-search]")).to_be_focused()
    trigger.tap()
    menu.get_by_role("link", name="档案").locator("svg").tap()
    phone.wait_for_url("**/archive/index.html")
    trigger.tap()
    expect(menu.locator("[aria-current=page]")).to_have_text("档案")
    menu.get_by_role("link", name="更新日志").tap()
    phone.wait_for_url("**/settings/index.html#settings-changelog-title")
    phone.evaluate("window.scrollTo(0, 0)")
    _frames(phone)
    trigger.tap()
    expect(menu).to_be_visible()
    expect(menu.locator("[aria-current=page]")).to_have_text("离线与设置")
    menu.get_by_role("link", name="关于").locator("svg").tap()
    phone.wait_for_url("**/settings/index.html#settings-app-title")
    expect(menu).to_be_hidden()
    expect(phone.locator("#settings-app-title")).to_be_in_viewport()
    phone.go_back()
    phone.wait_for_url("**/settings/index.html#settings-changelog-title")
    expect(menu).to_be_hidden()


def test_reopening_starts_at_first_link_after_small_window_scroll(
    phone: Page, pwa_server: str,
) -> None:
    phone.set_viewport_size({"width": 480, "height": 295})
    phone.add_init_script("delete Navigator.prototype.serviceWorker")
    phone.goto(f"{pwa_server}/2026-07/index.html", wait_until="domcontentloaded")
    phone.evaluate("document.documentElement.style.fontSize='200%'")
    trigger = phone.locator(_TOGGLE)
    menu = phone.locator(_MENU)
    trigger.tap()
    menu.evaluate("m => m.scrollTop = m.scrollHeight")
    _frames(phone)
    assert menu.evaluate("m => m.scrollTop > 0 && m.scrollWidth <= m.clientWidth+1")
    expect(menu.get_by_role("link", name="查看离线设置")).to_be_in_viewport()
    phone.keyboard.press("Escape")
    trigger.tap()
    _frames(phone)
    assert menu.evaluate("m => m.scrollTop") == 0
    expect(menu.get_by_role("link", name="档案")).to_be_in_viewport()


def test_queue_and_connectivity_preserve_a_safe_focus(
    phone: Page, delayed_manifest_server: str,
) -> None:
    _open(phone, delayed_manifest_server)
    status = phone.locator(_STATUS)
    actions = phone.locator(_ACTIONS)
    _arm_delayed_manifest(phone)
    actions.locator("button").press("Enter")
    expect(status).to_be_focused()
    _wait_for_queue(phone, 1)
    expect(status).to_have_text("已下载")
    expect(status).to_be_focused()
    remove = actions.get_by_role("button", name="移除离线缓存")
    remove.focus()
    phone.evaluate("""() => {
      window.activeRemove = document.activeElement;
      window.menuNotices = [];
      addEventListener('bsb:pwa-state', e => menuNotices.push(e.detail.reason));
    }""")
    for event in ("install", "offline", "online"):
        if event == "install":
            phone.evaluate("dispatchEvent(new Event('beforeinstallprompt'))")
        else:
            phone.context.set_offline(event == "offline")
        phone.wait_for_function("e => menuNotices.includes(e)", arg=event)
        phone.evaluate("window.BsbPwa.currentQueue()")
        _frames(phone)
        expect(remove).to_be_focused()
        assert phone.evaluate("activeRemove === document.activeElement")
    phone.once("dialog", lambda d: d.dismiss())
    remove.press("Enter")
    expect(remove).to_be_focused()
    expect(status).to_have_text("已下载")
    phone.once("dialog", lambda d: d.accept())
    remove.press("Enter")
    expect(status).to_have_text("未下载")
    expect(status).to_be_focused()
    expect(phone.locator(_MENU)).to_be_visible()


def test_menu_waits_for_connectivity_and_uses_only_its_own_progress(
    phone: Page, pwa_server: str,
) -> None:
    _open(phone, pwa_server)
    status = phone.locator(_STATUS)
    actions = phone.locator(_ACTIONS)
    phone.context.set_offline(True)
    expect(actions.locator("button")).to_be_disabled()
    expect(status).to_contain_text("需联网")
    phone.evaluate("BsbPwa.enqueue(['2026-04', '2026-07'])")
    expect(status).to_have_text("等待网络")
    expect(actions.get_by_role("link", name="查看下载任务")).to_be_visible()
    phone.evaluate("BsbPwa.pauseQueue()")
    expect(status).to_have_text("已暂停")
    # Leave the queue paused. Exercise cross-tab reads with a known progress record.
    phone.evaluate("""async () => {
      const cache = await caches.open(BsbPwa.META_CACHE);
      const put = (name, data) => cache.put(
        new URL('../__bsb_meta__/' + name + '.json', location.href),
        new Response(JSON.stringify(data)));
      const channel = new BroadcastChannel('bsb-pwa-state-v2');
      const queue = await BsbPwa.currentQueue();
      window.changeProgress = async (current, quarter) => {
        await put('queue', {...queue, current});
        await put('progress/' + current, {
          quarter, verified_resources: 1, total_resources: 4,
          verified_bytes: 100, total_bytes: 400,
        });
        channel.postMessage({type:'state-changed', areas:['queue']});
      };
    }""")
    phone.evaluate("changeProgress('2026-07', '2026-07')")
    expect(status).to_have_text("已暂停 · 25%")
    phone.evaluate("changeProgress('2026-04', '2026-04')")
    expect(status).to_have_text("已暂停")
    phone.evaluate("changeProgress('2026-07', '2026-07')")
    expect(status).to_have_text("已暂停 · 25%")
    phone.evaluate("changeProgress('2026-07', '2026-04')")
    expect(status).to_have_text("已暂停")
    phone.context.set_offline(False)
    phone.evaluate("BsbPwa.resumeQueue()")
    _wait_for_queue(phone, 2)
    expect(status).to_have_text("已下载")


def test_menu_ignores_late_reads_and_keeps_update_actions_distinct(
    phone: Page, pwa_server: str,
) -> None:
    _open(phone, pwa_server)
    status = phone.locator(_STATUS)
    actions = phone.locator(_ACTIONS)
    phone.evaluate("BsbPwa.enqueue(['2026-07'])")
    _wait_for_queue(phone, 1)
    expect(status).to_have_text("已下载")
    phone.evaluate("""async () => {
      const state = await BsbPwa.getQuarterState('2026-07');
      const cache = await caches.open(BsbPwa.META_CACHE);
      const key = new URL('../__bsb_meta__/quarters/2026-07.json',location.href);
      const channel = new BroadcastChannel('bsb-pwa-state-v2');
      window.changeVersion = async props => {
        await cache.put(key, new Response(JSON.stringify({...state, ...props})));
        channel.postMessage({type:'state-changed', areas:['quarter']});
      };
      const match = Cache.prototype.match;
      Cache.prototype.match = async function (request, ...args) {
        if (request.url !== key.href) return match.call(this, request, ...args);
        Cache.prototype.match = match;
        const response = await match.call(this, request, ...args);
        await new Promise(r => { window.releaseRead = r; });
        window.returned = true;
        return response;
      };
      await changeVersion({});
    }""")
    phone.wait_for_function("typeof window.releaseRead === 'function'")
    phone.evaluate("changeVersion({status:'UPDATE_AVAILABLE'})")
    expect(status).to_have_text("有更新")
    expect(actions.locator("button")).to_have_text("更新离线资料")
    phone.set_viewport_size({"width": 852, "height": 325})
    phone.evaluate("document.documentElement.style.fontSize='200%'")
    _frames(phone)
    _frames(phone)
    _fits(phone, 6)
    phone.evaluate("releaseRead()")
    phone.wait_for_function("window.returned === true")
    _frames(phone)
    expect(status).to_have_text("有更新")
    phone.evaluate("changeVersion({staging:{}})")
    expect(status).to_have_text("更新未完成")
    expect(actions.locator("button")).to_have_text("继续更新")
    phone.evaluate("changeVersion({active:null, staging:{}})")
    expect(status).to_have_text("下载未完成")
    expect(actions.locator("button")).to_have_text("继续离线下载")
    expect(actions.locator("a")).to_have_text("管理离线数据")


def test_slow_or_failed_registration_keeps_navigation_available(
    phone: Page, pwa_server: str,
) -> None:
    phone.add_init_script("""navigator.serviceWorker.register = () => new Promise(
      (_, reject) => { window.fail = () => reject(new Error("registration")); }
    )""")
    phone.goto(f"{pwa_server}/2026-07/index.html", wait_until="load")
    phone.locator(_TOGGLE).tap()
    expect(phone.locator(_STATUS)).to_have_text("准备中…")
    expect(phone.locator(_MENU).locator("a")).to_have_count(4)
    phone.evaluate("fail()")
    expect(phone.locator(_STATUS)).to_have_text("离线下载启动失败")
    expect(phone.locator(_ACTIONS).locator("button")).to_have_count(0)
    expect(phone.locator(_ACTIONS).locator("a")).to_have_attribute(
        "href", "../settings/index.html",
    )
    _fits(phone, 5)
