"""Mobile range picking, preview identity and the verified download queue."""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.test_mobile_menu_browser import phone as phone
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_pwa_browser import (
    _wait_for_pwa_startup_queue_quiescent,
    _wait_for_queue,
)
from tests.test_pwa_browser import pwa_server as pwa_server
from tests.test_pwa_browser import pwa_site as pwa_site
from tests.test_settings_recovery_browser import HOLD

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

PANEL = "[data-settings-selector]"
START = "[data-start-queue]"
PREVIEW = ".queue-preview"
RECEIPT = "[data-batch-receipt]"
NOTICE = "[data-batch-status]"
RECENT = [
    f"{year}-{month}" for year in range(2026, 2014, -1)
    for month in ("10", "07", "04", "01")
]


def _catalog(labels: list[str]) -> dict:
    return {
        "latest_quarter": labels[0],
        "years": sorted({int(q[:4]) for q in labels}),
        "quarters": [{"year": int(q[:4]), "quarter": q} for q in labels],
    }


def _open(page: Page, server: str, catalog: dict | None = None) -> None:
    if catalog:
        page.add_init_script("""
          const fetchData = window.fetch.bind(window);
          window.fetch = (...args) => String(args[0]).endsWith("archive-index.json")
            ? Promise.resolve(new Response(JSON.stringify(CATALOG)))
            : fetchData(...args);
        """.replace("CATALOG", json.dumps(catalog)))
    page.goto(f"{server}/settings/index.html", wait_until="domcontentloaded")
    _wait_for_pwa_startup_queue_quiescent(page)
    expect(page.locator(START)).to_be_enabled()


def _frames(page: Page) -> None:
    page.evaluate(
        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


def _align(page: Page) -> None:
    page.locator("#settings-selector-title").evaluate("""n => {
      const top = parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--safe-area-top"));
      scrollTo({top:scrollY+n.getBoundingClientRect().top-top-10, behavior:"instant"});
    }""")
    _frames(page)


def _choose(page: Page, field: str, value: str) -> None:
    root = page.locator(f"[data-queue-{field}]")
    trigger = root.get_by_role("combobox")
    trigger.tap()
    root.get_by_role("option", name=value, exact=True).tap()
    expect(trigger).to_have_text(value)
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(trigger).to_be_focused()
    expect(page.locator(PANEL + " [role=listbox]:visible")).to_have_count(0)


def test_range_fields_stay_reachable_on_rotation_and_text_scaling(
    phone: Page, pwa_server: str,
) -> None:
    _open(phone, pwa_server, _catalog(RECENT[:8]))
    panel = phone.locator(PANEL)
    for kind, names, count in [
        ("当前季度", ["范围"], 1),
        ("指定年份", ["范围", "年份"], 4),
        ("年份范围", ["范围", "起始年份", "结束年份"], 8),
        ("全部季度", ["范围"], 8),
    ]:
        phone.set_viewport_size({"width": 393, "height": 852})
        phone.evaluate("document.documentElement.style.fontSize='100%'")
        _frames(phone)
        _align(phone)
        _choose(phone, "kind", kind)
        assert panel.locator("label:visible").all_text_contents() == names
        expect(panel.locator(PREVIEW)).to_contain_text(f"{count} 个季度")
        expect(panel.locator(PREVIEW)).to_contain_text("2026 秋季")
        for width, height, scale in [
            (393, 852, 100), (393, 852, 150), (393, 852, 200), (852, 393, 100),
            (852, 325, 200), (320, 640, 200), (768, 1024, 100), (1280, 900, 100),
        ]:
            phone.set_viewport_size({"width": width, "height": height})
            phone.evaluate("s => document.documentElement.style.fontSize=s+'%'", scale)
            phone.emulate_media(color_scheme="dark" if scale == 200 else "light")
            _frames(phone)
            _align(phone)
            assert panel.evaluate("""(p, names) => {
              const root = document.documentElement;
              const safe = side => parseFloat(getComputedStyle(root)
                .getPropertyValue("--safe-area-" + side));
              const visible = selector => [...p.querySelectorAll(selector)]
                .filter(n => n.offsetWidth);
              const buttons = visible('button');
              return root.scrollWidth <= innerWidth + 1
                && visible('label').every((n,i) =>
                    n.control.getAttribute("aria-label") === names[i])
                && buttons.length === names.length + 1
                && buttons.every(n => {
                  const r = n.getBoundingClientRect();
                  const text = document.createRange();
                  text.selectNodeContents(n);
                  const line = parseFloat(getComputedStyle(n).lineHeight);
                  return text.getBoundingClientRect().height < line * 1.5
                    && Math.min(r.width,r.height) >= 44
                    && n.scrollWidth <= n.clientWidth + 1
                    && r.left >= safe('left') - 1
                    && r.right <= innerWidth - safe('right') + 1
                    && (innerWidth === 320 || (
                      r.top >= safe('top') - 1 &&
                      r.bottom <= innerHeight-safe('bottom')+1
                      && n.contains(document.elementFromPoint(
                        r.x + r.width/2, r.y + r.height/2))));
                });
            }""", names), (kind, width, height, scale)
            expect(panel.get_by_role("combobox", name="范围")).to_have_text(kind)


def _active(trigger: Locator) -> None:
    assert trigger.evaluate("""t => {
      const root = document.documentElement;
      const safe = side => parseFloat(getComputedStyle(root)
        .getPropertyValue("--safe-area-" + side));
      const item = document.getElementById(t.getAttribute('aria-activedescendant'));
      const menu = document.getElementById(t.getAttribute('aria-controls'));
      const m = menu.getBoundingClientRect(), r = item.getBoundingClientRect();
      return m.top >= safe('top')-1 && m.bottom <= innerHeight-safe('bottom')+1
        && r.top >= m.top-1 && r.bottom <= m.bottom+1
        && item.clientWidth+1 >= item.scrollWidth && Math.min(r.height,r.width) >= 44
        && item.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }""")


def test_year_menu_tracks_active_item_and_external_focus(
    phone: Page, pwa_server: str,
) -> None:
    _open(phone, pwa_server, _catalog(RECENT))
    _align(phone)
    _choose(phone, "kind", "年份范围")
    start = phone.get_by_role("combobox", name="起始年份")
    end = phone.get_by_role("combobox", name="结束年份")
    start.tap()
    _active(start)
    y = phone.evaluate("scrollY")
    for key in ("Home", "ArrowDown", "End", "ArrowUp"):
        phone.keyboard.press(key)
        _active(start)
    assert phone.evaluate("scrollY") == y
    phone.keyboard.press("Enter")
    expect(start).to_have_text("2016")
    start.press("Space")
    phone.keyboard.press("Home")
    phone.keyboard.press("Escape")
    expect(start).to_be_focused()
    expect(start).to_have_text("2016")
    start.press("Enter")
    phone.keyboard.press("Tab")
    expect(end).to_be_focused()
    expect(start).to_have_attribute("aria-expanded", "false")
    phone.set_viewport_size({"width": 852, "height": 393})
    _frames(phone)
    _align(phone)
    end.press("Enter")
    end.press("End")
    phone.set_viewport_size({"width": 852, "height": 325})
    _frames(phone)
    _active(end)
    start.focus()
    expect(end).to_have_attribute("aria-expanded", "false")
    start.tap()
    start.tap()
    expect(start).to_have_attribute("aria-expanded", "false")
    start.tap()
    phone.locator("#settings-selector-title").tap()
    expect(start).to_have_attribute("aria-expanded", "false")
    expect(start).to_have_text("2016")


def _queue(page: Page) -> dict:
    return page.evaluate("BsbPwa.currentQueue()")


def test_sparse_years_reversed_limits_and_actual_queue_match(
    phone: Page, pwa_server: str,
) -> None:
    # Hold only the test manifests. Selection, merging and persistence are real.
    phone.add_init_script("""
        const original = window.fetch.bind(window);
        window.fetch = (...args) => String(args[0]).includes("/data/offline-v2/")
          ? new Promise(() => {}) : original(...args);
    """)
    labels = ["2026-10", "2026-01", "2024-10", "2024-04", "2022-07"]
    catalog = _catalog(labels[::-1])
    catalog["latest_quarter"] = "2024-04"
    _open(phone, pwa_server, catalog)
    _align(phone)
    preview = phone.locator(PREVIEW)
    start = phone.locator(START)
    receipt = phone.locator(RECEIPT)

    def submit(expected: list[str], first: str, last: str = "") -> None:
        expect(preview).to_contain_text(f"{len(expected)} 个季度")
        expect(preview).to_contain_text(first)
        if last:
            expect(preview).to_contain_text(f"{first} → {last}")
        start.press("Enter")
        expect(receipt).to_be_visible()
        expect(receipt).to_be_focused()
        assert _queue(phone)["labels"] == expected
        phone.evaluate("BsbPwa.cancelQueue()")
        expect(phone.locator("[data-queue-progress]")).to_contain_text("已取消")

    submit(["2024-04"], "2024 春季")
    _choose(phone, "kind", "指定年份")
    _choose(phone, "year-value", "2024")
    submit(labels[2:4], "2024 秋季", "2024 春季")
    _choose(phone, "kind", "年份范围")
    _choose(phone, "from", "2026")
    _choose(phone, "to", "2024")
    submit(labels[:4], "2026 秋季", "2024 春季")
    _choose(phone, "from", "2024")
    submit(labels[2:4], "2024 秋季", "2024 春季")
    _choose(phone, "kind", "全部季度")
    submit(labels, "2026 秋季", "2022 夏季")


def test_slow_submit_is_single_retryable_and_opens_real_tasks(
    phone: Page, pwa_server: str,
) -> None:
    phone.add_init_script("""
      const put = Cache.prototype.put;
      window.attempts = 0;
      Cache.prototype.put = async function(request, response) {
        if (window.armed && request.url?.endsWith("/queue.json")) {
          const data = await response.clone().json();
          if (data.state === "downloading" && !data.current && !data.succeeded.length) {
            window.attempts++;
            if (window.attempts === 1) {
              await new Promise(resolve => window.fail = resolve);
              throw Error("test storage busy");
            }
          }
        }
        return put.call(this, request, response);
      };
    """)
    _open(phone, pwa_server)
    _align(phone)
    _choose(phone, "kind", "全部季度")
    start = phone.locator(START)
    start.evaluate("n => {window.armed=true; n.click(); n.click(); n.click()}")
    phone.wait_for_function("!!window.fail")
    expect(start).to_be_disabled()
    expect(start).to_have_text("正在加入…")
    phone.locator("#settings-selector-title").tap()
    phone.evaluate("scrollTo({top:0, behavior:'instant'})")
    _frames(phone)
    phone.evaluate("window.fail()")
    expect(phone.locator(NOTICE)).to_contain_text("未能加入队列")
    _frames(phone)
    assert phone.evaluate("scrollY") == 0
    expect(phone.locator(RECEIPT)).to_be_hidden()
    expect(start).to_be_enabled()
    assert _queue(phone)["labels"] == []
    assert phone.evaluate("attempts") == 1
    start.tap()
    receipt = phone.locator(RECEIPT)
    expect(receipt).to_contain_text("已提交 2 个季度")
    expect(phone.locator(NOTICE)).to_be_hidden()
    _wait_for_queue(phone, 2)
    assert _queue(phone)["succeeded"] == ["2026-07", "2026-04"]
    assert phone.evaluate("attempts") == 2
    receipt.tap()
    expect(phone.locator("#settings-queue-title")).to_be_focused()
    expect(phone.locator("[data-queue-progress]")).to_contain_text("已全部下载")
    expect(phone.locator("[data-quarter-menu]")).to_have_count(2)


def test_tap_during_catalog_refresh_never_submits_a_larger_selection(
    phone: Page, pwa_server: str,
) -> None:
    phone.add_init_script(HOLD)
    phone.goto(f"{pwa_server}/settings/index.html", wait_until="domcontentloaded")
    _wait_for_pwa_startup_queue_quiescent(phone)
    phone.wait_for_function("reads.length === 1")
    phone.evaluate("data => reads[0](data)", _catalog(RECENT[:8]))
    expect(phone.locator(START)).to_be_enabled()
    _align(phone)
    _choose(phone, "kind", "全部季度")
    _frames(phone)
    # Hold just one paint. The catalog arrives while the enabled button and
    # the old count are still on screen. Deliver the tap in that interval.
    phone.evaluate("""() => {
      const raf = window.requestAnimationFrame.bind(window);
      const waiting = [];
      window.requestAnimationFrame = callback => waiting.push(callback);
      window.paint = () => {
        window.requestAnimationFrame = raf;
        waiting.forEach(callback => raf(callback));
      };
      dispatchEvent(new Event("online"));
    }""")
    assert phone.evaluate("reads.length") == 2
    phone.evaluate("data => reads[1](data)", _catalog(RECENT[:9]))
    phone.wait_for_function(
        "document.querySelector('[data-settings-index]').hidden", polling=10,
    )
    start = phone.locator(START)
    assert start.evaluate("""button => {
      const count = document.querySelector('.queue-preview strong').textContent;
      const enabled = !button.disabled;
      button.click();
      window.paint();
      return count === "8 个季度" && enabled;
    }""")
    expect(phone.locator(PREVIEW)).to_contain_text("9 个季度")
    expect(phone.locator(NOTICE)).to_contain_text("请核对")
    _frames(phone)
    assert _queue(phone)["labels"] == []
    expect(phone.locator(RECEIPT)).to_be_hidden()
    expect(start).to_be_enabled()


def test_reconnect_preserves_valid_selection_and_flags_replacement(
    phone: Page, pwa_server: str,
) -> None:
    phone.add_init_script(HOLD)
    phone.goto(f"{pwa_server}/settings/index.html", wait_until="domcontentloaded")
    _wait_for_pwa_startup_queue_quiescent(phone)

    def respond(index: int, labels: list[str]) -> None:
        phone.wait_for_function(f"reads.length === {index + 1}")
        phone.evaluate("([i, catalog]) => reads[i](catalog)", [index, _catalog(labels)])
        expect(phone.locator(START)).to_be_enabled()

    def disconnect() -> None:
        phone.context.set_offline(True)
        expect(phone.locator(START)).to_be_hidden()
        phone.context.set_offline(False)

    respond(0, RECENT[:8])
    _align(phone)
    _choose(phone, "kind", "指定年份")
    _choose(phone, "year-value", "2025")
    phone.locator("[data-queue-year-value] .select-trigger").press("Enter")
    disconnect()
    expect(phone.locator("#settings-selector-title")).to_be_focused()
    respond(1, RECENT[:8])
    expect(phone.locator(PREVIEW)).to_contain_text("2025 秋季")
    expect(phone.locator(NOTICE)).to_be_hidden()
    disconnect()
    respond(2, RECENT[:7])
    expect(phone.locator(NOTICE)).to_contain_text("请核对")
    expect(phone.locator(PREVIEW)).to_contain_text("3 个季度")
    disconnect()
    respond(3, RECENT[:4])
    expect(phone.locator(NOTICE)).to_contain_text("原年份已不在目录中")
    expect(phone.locator(PREVIEW)).to_contain_text("1 个季度")
    expect(phone.get_by_role("combobox", name="范围")).to_have_text("当前季度")
    assert _queue(phone)["labels"] == []


@pytest.mark.parametrize(("width", "height"), [(393, 852), (852, 325)])
def test_doubled_text_on_entry_and_batch_receipt_near_the_home_indicator(
    phone: Page, pwa_server: str, width: int, height: int,
) -> None:
    phone.set_viewport_size({"width": width, "height": height})
    phone.add_init_script("""
      document.addEventListener("DOMContentLoaded", () => {
        document.documentElement.style.fontSize = "200%";
      });
      const original = window.fetch.bind(window);
      window.fetch = (...args) => String(args[0]).includes("/data/offline-v2/")
        ? new Promise(() => {}) : original(...args);
    """)
    _open(phone, pwa_server, _catalog(RECENT[:8]))
    _align(phone)
    _choose(phone, "kind", "年份范围")
    expect(phone.locator(PREVIEW)).to_contain_text("8 个季度")
    assert phone.locator(PANEL + " .select-trigger:visible").evaluate_all("""nodes => {
      return nodes.length === 3 && nodes.every(n => {
        const r = document.createRange();
        r.selectNodeContents(n);
        return r.getBoundingClientRect().height < 1.5 *
          parseFloat(getComputedStyle(n).lineHeight);
      });
    }""")
    start = phone.locator(START)
    start.evaluate("""n => {
      const bottom = parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--safe-area-bottom"));
      const y = scrollY + n.getBoundingClientRect().bottom - innerHeight + bottom + 10;
      scrollTo({top:y, behavior:"instant"});
    }""")
    _frames(phone)
    start.tap()
    expect(phone.locator("[data-task-link]")).to_have_count(8)
    receipt = phone.locator(RECEIPT)
    expect(receipt).to_contain_text("已提交 8 个季度")
    _frames(phone)
    assert receipt.evaluate("""n => {
      const r = n.getBoundingClientRect();
      const safe = k => parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--safe-area-" + k));
      return r.bottom <= innerHeight-safe("bottom")+1 && r.top >= safe("top")-1
        && document.documentElement.scrollWidth <= innerWidth+1
        && n.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }""")
    assert _queue(phone)["labels"] == RECENT[:8]
    receipt.tap()
    expect(phone.locator("#settings-queue-title")).to_be_focused()
    expect(phone.locator("#settings-queue-title")).to_be_in_viewport(ratio=1)
