"""Offline Settings reading order, queue attribution and narrow-screen actions."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import site_server as site_server
from tests.test_settings_recovery_browser import tab as tab

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

SEED = """
const entries = new Map();
const match = Cache.prototype.match;
Cache.prototype.match = async function(request, ...opts) {
  const path = new URL(request.url || request, location.href).pathname;
  if (entries.has(path)) return new Response(JSON.stringify(entries.get(path)));
  return match.call(this, request, ...opts);
};
window.tick = () => {
  entries.get("/__bsb_meta__/progress/2026-04.json").verified_bytes = 900;
};
{
  const put = (path, data) => entries.set("/__bsb_meta__/" + path + ".json", data);
  const current = "2026-04", failed = "2026-07";
  const progress = (quarter, count) => ({
    quarter, verified_bytes: count * 100, total_bytes: 1000,
    verified_resources: count, total_resources: 10
  });
  put("queue", {schema:2, generation:"a", state:"paused",
    labels:[failed, current], current, failed:[failed],
    errors:[{quarter:failed,stage:"resource",summary:"HTTP 503"}]});
  put("progress/" + current, progress(current, 8));
  if (mode !== "missing") {
    const value = progress(mode === "wrong" ? current : failed, 2);
    if (mode === "overflow") value.verified_bytes = 1200;
    put("progress/" + failed, value);
  }
}
"""


@pytest.mark.parametrize("mode", ["normal", "missing", "wrong", "overflow"])
def test_paused_and_failed_quarters_have_separate_progress(
    tab: Page, site_server: str, mode: str
) -> None:
    tab.add_init_script(f"const mode = '{mode}';" + SEED)
    tab.goto(f"{site_server}/settings/index.html")
    task = tab.locator("[data-queue-progress]")
    expect(task).to_contain_text("80%")
    expect(task).to_contain_text("2026-04")
    failure = tab.locator(".queue-failure")
    expect(failure).to_be_visible()
    assert "80%" not in failure.inner_text()
    assert "2026-07" in failure.inner_text()
    if mode == "normal":
        assert "20%" in failure.inner_text()
    else:
        assert "%" not in failure.inner_text()
    details = tab.locator(".queue-errors")
    details.locator("summary").press("Enter")
    expect(details).to_contain_text("HTTP 503")
    tab.evaluate("""async () => {
      window.tick();
      const bus = new BroadcastChannel("bsb-pwa-state-v2");
      bus.postMessage({type:"state-changed", areas:["queue"]});
      bus.close();
    }""")
    expect(task).to_contain_text("90%")
    assert details.evaluate("el => el.open")
    expect(details.locator("summary")).to_be_focused()
    assert "90%" not in failure.inner_text()


@pytest.mark.parametrize("width", [360, 393, 768, 1280])
def test_settings_queue_and_local_actions_precede_long_archive(
    tab: Page, site_server: str, width: int
) -> None:
    tab.set_viewport_size({"width": width, "height": 820})
    if width >= 768:
        tab.emulate_media(color_scheme="light")
    tab.add_init_script("""
      const original = window.fetch.bind(window);
      window.fetch = async (...args) => {
        if (!String(args[0]).endsWith("archive-index.json")) return original(...args);
        const years = Array.from({length:12}, (_,i) => 2026-i);
        return new Response(JSON.stringify({years, latest_quarter:"2026-10",
          quarters:years.flatMap(year => ["01","04","07","10"].map(month =>
            ({year, quarter:year+"-"+month}))) }));
      };
    """)
    tab.goto(f"{site_server}/settings/index.html")
    expect(tab.locator("[data-offline-quarter]")).to_have_count(48)
    queue = tab.locator("[data-settings-queue]")
    assert queue.evaluate("el => el.getBoundingClientRect().bottom < innerHeight")
    assert queue.evaluate("el => el.clientHeight < 96")
    row = tab.locator("[data-offline-quarter]").first
    assert row.evaluate("el => el.getBoundingClientRect().bottom < innerHeight")
    assert row.locator("span").first.evaluate(
        "el => parseFloat(getComputedStyle(el).fontSize) >= 14"
    )
    assert row.locator("[data-quarter-action]").evaluate("""el => {
      const r = el.getBoundingClientRect();
      return Math.min(r.width,r.height) >= 44 &&
        el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }""")
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(tab.locator("[data-settings-storage]")).to_contain_text("持久存储")
    expect(tab.locator("[data-settings-app]")).to_contain_text("应用更新")

    toggle = tab.locator("[data-more-quarters]")
    expect(toggle).to_contain_text("43")
    expect(tab.locator("[data-offline-quarter]:visible")).to_have_count(5)
    before = toggle.evaluate("el => el.offsetTop")
    if width < 768:
        toggle.tap()
    else:
        toggle.press("Enter")
    expect(tab.locator("[data-offline-quarter]:visible")).to_have_count(48)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    assert toggle.evaluate("el => el.offsetTop") == before
    toggle.press("Enter")
    expect(tab.locator("[data-offline-quarter]:visible")).to_have_count(5)
    expect(toggle).to_be_focused()

    # The saved quarter is older than the five newest public quarters.
    tab.evaluate("""async () => {
      const cache = await caches.open("bsb-meta-v2");
      const url = new URL("../__bsb_meta__/quarters/2015-01.json", location.href);
      await cache.put(new Request(url), new Response(JSON.stringify({
        quarter:"2015-01", status:"COMPLETE", active:{quarter:"2015-01"}
      })));
      const bus = new BroadcastChannel("bsb-pwa-state-v2");
      bus.postMessage({type:"state-changed", areas:["quarter"]});
      bus.close();
    }""")
    saved = tab.locator('[data-offline-quarter="2015-01"]')
    expect(saved).to_be_visible()
    expect(toggle).to_contain_text("42")
    menu = saved.locator("[data-quarter-action]")
    menu.press("Enter")
    link = saved.get_by_role("link", name="查看季度")
    link.press("Escape")
    expect(link).to_be_hidden()
    expect(menu).to_be_focused()
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize(
    ("state", "label"),
    [
        ("idle", "已全部下载"),
        ("cancelled", "已取消"),
        ("waiting-network", "等待网络"),
        ("downloading", "正在下载"),
    ],
)
def test_queue_state_never_borrows_unrelated_progress(
    tab: Page, site_server: str, state: str, label: str
) -> None:
    tab.add_init_script(
        f"const mode='normal', fixtureState='{state}';"
        + SEED
        + """
        const finished = ["idle", "cancelled"].includes(fixtureState);
        entries.set("/__bsb_meta__/queue.json", {
          schema:2, generation:"b", state:fixtureState, labels:["2026-04"],
          current: finished ? null : "2026-04",
          succeeded: fixtureState === "idle" ? ["2026-04"] : []
        });
        entries.get("/__bsb_meta__/progress/2026-04.json").quarter = "2026-07";
        """
    )
    tab.goto(f"{site_server}/settings/index.html")
    task = tab.locator("[data-queue-progress]")
    expect(task).to_contain_text(label)
    assert "%" not in task.inner_text()
    assert not tab.locator(".queue-failure").count()
    assert not task.locator("progress").count()
