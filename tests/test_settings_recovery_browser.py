"""Local-first Settings, independent refreshes and stable download controls."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

HOLD = """
const original = window.fetch.bind(window);
window.reads = [];
window.fetch = async (...args) => {
  if (!String(args[0]).endsWith("archive-index.json")) return original(...args);
  return new Promise(resolve => reads.push(async result => {
    if (result === "ok") resolve(await original(...args));
    else if (result === "fail") resolve(new Response(null, {status:503}));
    else resolve(new Response(JSON.stringify(result)));
  }));
};
"""
TRIGGER = "[data-queue-kind] .select-trigger"
START = "[data-start-queue]"
RETRY = "[data-index-retry]"
NOTICE = "[data-settings-index]"


@pytest.fixture
def tab(motion_browser: Browser) -> Iterator[Page]:
    context = motion_browser.new_context(
        viewport={"width": 360, "height": 800},
        has_touch=True,
        color_scheme="dark",
        reduced_motion="reduce",
        service_workers="block",
    )
    page = context.new_page()
    page.set_default_timeout(4500)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        yield page
    finally:
        context.close()
    assert not errors


@pytest.mark.parametrize("width", [360, 1280])
@pytest.mark.parametrize("failure", ["fail", {"years": [2026], "quarters": []}])
def test_local_sections_available_before_index_and_retry(
    tab: Page,
    site_server: str,
    width: int,
    failure: object,
) -> None:
    tab.set_viewport_size({"width": width, "height": 860})
    if width > 768:
        tab.emulate_media(color_scheme="light")
    tab.add_init_script(HOLD)
    tab.goto(f"{site_server}/settings/index.html")
    expect(tab.locator("[data-queue-progress]")).to_be_visible(timeout=1800)
    expect(tab.locator(NOTICE)).to_contain_text("正在读取")
    expect(tab.locator("[data-settings-quarters]")).to_contain_text("本机")
    assert tab.evaluate("reads.length") == 1
    tab.evaluate("result => reads[0](result)", failure)
    retry = tab.locator(RETRY)
    expect(retry).to_be_visible()
    assert not tab.locator(START).is_visible()
    retry.scroll_into_view_if_needed()
    assert retry.evaluate("""el => {
      const r = el.getBoundingClientRect();
      return Math.min(r.width, r.height) >= 44
        && el.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2))
        && document.documentElement.scrollWidth <= innerWidth;
    }""")
    if width == 360:
        retry.tap()
    else:
        retry.press("Enter")
    retry.evaluate("el => el.click()")
    tab.wait_for_function("reads.length === 2")
    tab.evaluate("reads[1]('ok')")
    expect(tab.locator("[data-offline-quarter]")).to_have_count(2)
    expect(tab.locator(TRIGGER)).to_be_visible()
    assert tab.evaluate("reads.length") == 2
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_empty_index_and_stale_response_after_reconnect(
    tab: Page, site_server: str
) -> None:
    tab.add_init_script(HOLD)
    tab.goto(f"{site_server}/settings/index.html")
    tab.wait_for_function("reads.length === 1")
    tab.context.set_offline(True)
    expect(tab.locator(NOTICE)).to_contain_text("离线", timeout=2200)
    tab.context.set_offline(False)
    tab.wait_for_function("reads.length === 2")
    tab.evaluate("reads[1]({years:[], quarters:[], latest_quarter:null})")
    expect(tab.locator(NOTICE)).to_contain_text("暂无")
    tab.evaluate("reads[0]('ok')")
    tab.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )
    expect(tab.locator(NOTICE)).to_contain_text("暂无")
    assert not tab.locator(START).is_visible()
    assert not tab.locator("[data-offline-quarter]").count()


def test_storage_estimate_does_not_block_selector_or_lose_its_result(
    tab: Page,
    site_server: str,
) -> None:
    tab.add_init_script("""
      Object.defineProperty(navigator, "storage", {configurable:true, value:{
        estimate: () => new Promise(r => window.finishEstimate = r)
      }});
    """)
    tab.goto(f"{site_server}/settings/index.html")
    tab.wait_for_function("!!window.finishEstimate")
    trigger = tab.locator(TRIGGER)
    expect(trigger).to_be_visible(timeout=2000)
    trigger.press("Enter")
    trigger.press("End")
    trigger.press("Enter")
    expect(tab.locator(".queue-preview")).to_contain_text("2 个季度")
    expect(trigger).to_be_focused()
    tab.evaluate("finishEstimate({usage:4096,quota:8192})")
    expect(tab.locator("[data-settings-storage]")).to_contain_text("4.0 KiB")
    expect(trigger).to_be_focused()


def test_local_read_can_be_retried_while_other_sections_work(
    tab: Page, site_server: str
) -> None:
    tab.add_init_script("""
      const keys = Cache.prototype.keys;
      Cache.prototype.keys = function(...args) {
        if (!window.allowRead) return Promise.reject(new Error("fixture read failed"));
        return keys.apply(this, args);
      };
    """)
    tab.goto(f"{site_server}/settings/index.html")
    retry = tab.locator("[data-settings-quarters] [data-settings-retry]")
    expect(retry).to_be_visible(timeout=2000)
    expect(tab.locator(TRIGGER)).to_be_visible()
    expect(tab.locator("[data-queue-progress]")).to_be_visible()
    retry.evaluate("""el => el.addEventListener("click", () => {
      window.allowRead = true;
    }, {capture: true})""")
    retry.click()
    expect(tab.locator("[data-offline-quarter]")).to_have_count(2)
    expect(retry).to_have_count(0)


def test_storage_failure_can_retry_without_resetting_selection(
    tab: Page, site_server: str
) -> None:
    tab.add_init_script("""
      let attempts = 0;
      Object.defineProperty(navigator, "storage", {configurable:true, value:{
        estimate: async () => {
          if (!attempts++) throw new Error("storage unavailable");
          return {usage:1024,quota:8192};
        }
      }});
    """)
    tab.goto(f"{site_server}/settings/index.html")
    trigger = tab.locator(TRIGGER)
    trigger.press("Enter")
    trigger.press("End")
    trigger.press("Enter")
    expect(tab.locator(".queue-preview")).to_contain_text("2 个季度")
    tab.locator("[data-estimate-retry]").click()
    expect(tab.locator("[data-settings-storage]")).to_contain_text("1.0 KiB")
    expect(tab.locator(".queue-preview")).to_contain_text("2 个季度")
    tab.context.set_offline(True)
    expect(tab.locator(NOTICE)).to_contain_text("离线")
    tab.context.set_offline(False)
    expect(tab.locator(".queue-preview")).to_contain_text("2 个季度")
    expect(trigger).to_contain_text("全部季度")
