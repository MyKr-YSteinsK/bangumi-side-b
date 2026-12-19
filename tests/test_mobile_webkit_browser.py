from __future__ import annotations

import functools
import http.server
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, Route, sync_playwright

from tests.test_site_builder import _build_fixture
from tests.test_unified_site_browser import _server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

@pytest.fixture(scope="session")
def mobile_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("mobile-motion-site")
    builder, _ = _build_fixture(
        root,
        include_same_quarter_tv=True,
        extra_same_quarter_tv=24,
    )
    builder.build()
    return root / "dist" / "site"


@pytest.fixture(scope="session")
def site_server(mobile_site: Path) -> Iterator[str]:
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler,
        directory=str(mobile_site),
    )
    server = _server(handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture(scope="module", params=("chromium", "webkit"))
def motion_browser(request: pytest.FixtureRequest) -> Iterator[Browser]:
    with sync_playwright() as runner:
        browser = getattr(runner, request.param).launch()
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def motion_page(motion_browser: Browser) -> Iterator[Page]:
    context = motion_browser.new_context(
        service_workers="block",
        viewport={"width": 393, "height": 852},
    )
    page = context.new_page()
    page.emulate_media(reduced_motion="no-preference")
    page.set_default_timeout(8000)
    try:
        yield page
    finally:
        context.close()


def phone_page(
    browser: Browser, width: int, height: int, scale: int,
    *, allow_workers: bool = False,
) -> Page:
    page = browser.new_page(
        viewport={"width": width, "height": height}, is_mobile=True, has_touch=True,
        device_scale_factor=3, service_workers="allow" if allow_workers else "block",
        reduced_motion="reduce", color_scheme="dark" if scale == 200 else "light",
    )
    page.set_default_timeout(8000)
    page.add_init_script("""
      document.addEventListener("DOMContentLoaded", () => {
        const style = document.documentElement.style;
        style.fontSize = "SCALE%";
        function insets() {
          const values = innerWidth === 852 ? [0, 59, 21, 59]
            : innerWidth === 393 ? [59, 0, 34, 0] : [16, 16, 16, 16];
          ["top", "right", "bottom", "left"].forEach((side, i) =>
            style.setProperty("--safe-area-" + side, values[i] + "px"));
        }
        insets();
        addEventListener("resize", insets);
      });
    """.replace("SCALE", str(scale)))
    return page


def _open_quarter(page: Page, site_server: str) -> None:
    page.set_default_timeout(20000)
    page.set_default_navigation_timeout(20000)
    page.goto(f"{site_server}/2026-07/index.html")
    page.wait_for_selector(".subject-row")
    page.wait_for_function(
        "document.querySelector('[data-results-summary]')?.textContent.includes(' / ')"
    )


@pytest.mark.parametrize("page_kind", ["quarter", "archive"])
def test_mobile_filter_popstate_discards_draft_and_preserves_applied_state(
    motion_page: Page,
    site_server: str,
    page_kind: str,
) -> None:
    page = motion_page
    if page_kind == "quarter":
        _open_quarter(page, site_server)
    else:
        page.goto(f"{site_server}/archive/index.html?year=2026")
        page.wait_for_function(
            "document.querySelector('[data-results-summary]')"
            "?.textContent.includes(' / ')"
        )

    root = page.locator(
        '[data-page="quarter"][data-archive-app]'
        if page_kind == "quarter"
        else '[data-page="archive"][data-archive-app]'
    )
    toggle = root.locator("[data-filter-toggle]")
    toggle.click()
    page.get_by_label("续播").check()
    root.locator(".filter-apply-mobile").click()
    page.wait_for_function(
        "document.querySelector('[data-filter-panel]')?.hidden === true"
    )
    applied_keys = root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    )
    assert applied_keys
    max_result_count = 2 if page_kind == "quarter" else 25
    assert len(applied_keys) < max_result_count

    # A same-document state entry is needed to exercise real browser Back while
    # the filter sheet is open; the application does not create filter entries.
    base_url = page.url
    base_state = page.evaluate("history.state")
    page.evaluate(
        "history.pushState({plan57SyntheticEntry: true}, '', location.href)"
    )
    history_length = page.evaluate("history.length")
    toggle.click()
    draft_checkbox = page.get_by_label("续播")
    assert draft_checkbox.is_checked()
    draft_checkbox.uncheck()
    assert root.get_attribute("data-workspace-mode") == "filter"
    assert toggle.get_attribute("aria-expanded") == "true"

    page.evaluate("""() => {
      const calls = window.__plan57Calls = {
        pushState: 0, replaceState: 0, back: 0, focus: 0, scrollTo: 0,
      };
      const originals = window.__plan57Originals = {
        history: {}, focus: HTMLElement.prototype.focus, scrollTo: window.scrollTo,
      };
      for (const method of ['pushState', 'replaceState', 'back']) {
        const original = History.prototype[method];
        originals.history[method] = original;
        History.prototype[method] = function(...args) {
          calls[method] += 1;
          return original.apply(this, args);
        };
      }
      HTMLElement.prototype.focus = function(...args) {
        calls.focus += 1;
        return originals.focus.apply(this, args);
      };
      window.scrollTo = (...args) => {
        calls.scrollTo += 1;
        return originals.scrollTo.apply(window, args);
      };
    }""")
    page.go_back()
    page.wait_for_function(
        "document.querySelector('[data-page][data-archive-app]')"
        "?.dataset.workspaceMode === 'scope'"
    )
    assert page.url == base_url
    assert page.evaluate("history.length") == history_length
    assert page.evaluate("history.state") == base_state
    assert root.locator("[data-filter-panel]").is_hidden()
    assert toggle.get_attribute("aria-expanded") == "false"
    assert root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    ) == applied_keys
    assert page.evaluate("window.__plan57Calls") == {
        "pushState": 0,
        "replaceState": 0,
        "back": 0,
        "focus": 0,
        "scrollTo": 0,
    }
    page.evaluate("""() => {
      const originals = window.__plan57Originals;
      for (const [method, original] of Object.entries(originals.history)) {
        History.prototype[method] = original;
      }
      HTMLElement.prototype.focus = originals.focus;
      window.scrollTo = originals.scrollTo;
    }""")

    toggle.click()
    assert page.get_by_label("续播").is_checked()
    page.get_by_role("button", name="关闭筛选").click()
    page.go_forward()
    assert page.url == base_url
    # The Archive normalizes its own history.state during restoration. Verify
    # browser-visible traversal and applied results rather than this test-only
    # marker on the synthetic entry.
    assert page.evaluate("history.length") == history_length
    assert root.get_attribute("data-workspace-mode") == "scope"
    assert root.locator("[data-filter-panel]").is_hidden()
    assert root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    ) == applied_keys

    toggle.click()
    draft_checkbox = page.get_by_label("续播")
    assert draft_checkbox.is_checked()
    draft_checkbox.uncheck()
    page.go_back()
    page.wait_for_function(
        "document.querySelector('[data-page][data-archive-app]')"
        "?.dataset.workspaceMode === 'scope'"
    )
    assert page.url == base_url
    assert page.evaluate("history.length") == history_length
    assert root.locator("[data-filter-panel]").is_hidden()
    assert root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    ) == applied_keys


@pytest.mark.parametrize("page_kind", ["quarter", "archive"])
def test_mobile_filter_forward_restores_ui_generated_detail_hash(
    motion_page: Page,
    site_server: str,
    page_kind: str,
) -> None:
    page = motion_page
    if page_kind == "quarter":
        _open_quarter(page, site_server)
        root = page.locator('[data-page="quarter"][data-archive-app]')
    else:
        page.goto(f"{site_server}/archive/index.html?year=2026")
        root = page.locator('[data-page="archive"][data-archive-app]')
        page.wait_for_function(
            "document.querySelector('[data-results-summary]')"
            "?.textContent.includes(' / ')"
        )
        page.wait_for_function("""() => {
          const root = document.querySelector(
            '[data-page="archive"][data-archive-app]'
          );
          const master = document.querySelector('.master-pane');
          const label = document.querySelector('[data-archive-scope-label]');
          return root?.dataset.scopePending !== 'true' && !master?.inert
            && label?.textContent.includes('YEAR / 2026');
        }""")
        root.locator('[data-scope-choice="range"]').click()
        page.wait_for_function("""() => {
          const from = document.querySelector('[data-archive-from]');
          const apply = document.querySelector('[data-range-apply]');
          const root = document.querySelector('[data-page][data-archive-app]');
          return from && apply && apply.getClientRects().length > 0
            && [...root.getAnimations({ subtree: true })].every(animation =>
              animation.playState !== 'running' && animation.playState !== 'pending'
            );
        }""")
        page.locator("[data-archive-from]").fill("2026")
        page.locator("[data-archive-to]").fill("2026")
        page.locator("[data-range-apply]").click()
        page.wait_for_function("""() => {
          const root = document.querySelector(
            '[data-page="archive"][data-archive-app]'
          );
          const master = document.querySelector('.master-pane');
          const label = document.querySelector('[data-archive-scope-label]');
          return root?.dataset.scopePending !== 'true' && !master?.inert
            && label?.textContent.includes('RANGE / 2026—2026');
        }""")

    # Keep a real applied filter while exercising a separate, discarded draft.
    root.locator("[data-filter-toggle]").click()
    page.get_by_label("续播").check()
    root.locator(".filter-apply-mobile").click()
    page.wait_for_function(
        "document.querySelector('[data-filter-panel]')?.hidden === true"
    )
    page.wait_for_function("""() => {
      const rows = document.querySelectorAll(
        '[data-page][data-archive-app] .subject-row:not([hidden])'
      );
      return [...rows].every(row =>
        !row.classList.contains('is-entering')
        && row.getAnimations({ subtree: true }).every(animation =>
          animation.playState !== 'running' && animation.playState !== 'pending'
        )
      );
    }""")
    applied_keys = root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    )
    assert len(applied_keys) == 1, applied_keys
    row = root.locator(".subject-row:visible").first
    assert row.get_attribute("data-subject-id") == "101"
    list_url = page.url
    list_state = page.evaluate("history.state")
    list_history_length = page.evaluate("history.length")

    # This click, rather than test-injected history, creates the detail hash.
    row.locator("[data-open-subject]").click()
    page.wait_for_function(
        "location.hash === '#bgm-101'"
        " && document.querySelector('[data-page][data-archive-app]')"
        "?.dataset.workspaceMode === 'detail'"
        " && !document.querySelector('[data-detail-panel]')?.hidden"
    )
    detail_url = page.url
    detail_state = page.evaluate("history.state")
    detail_history_length = page.evaluate("history.length")
    detail_key = row.get_attribute("data-record-key")
    expected_detail_url = f"{list_url}#bgm-101"
    if page_kind == "archive":
        # Archive detail links encode the selected airing separately from ID.
        expected_detail_url = f"{list_url}&occ=2026-07.continuing#bgm-101"
    assert detail_url == expected_detail_url
    assert detail_history_length == list_history_length + 1
    assert detail_state == {
        "bsbDetailEntry": True,
        "bsbDetailKey": detail_key,
    }
    assert page.locator("[data-detail-panel] .detail-id").inner_text() == (
        "条目 101"
    )

    page.go_back()
    page.wait_for_function(
        "!location.hash"
        " && document.querySelector('[data-page][data-archive-app]')"
        "?.dataset.workspaceMode === 'scope'"
        " && document.querySelector('[data-detail-panel]')?.hidden === true"
    )
    assert page.url == list_url
    assert page.evaluate("history.state") == list_state
    assert page.evaluate("history.length") == detail_history_length
    if page_kind == "archive":
        assert "RANGE / 2026—2026" in root.locator(
            "[data-archive-scope-label]"
        ).inner_text()

    toggle = root.locator("[data-filter-toggle]")
    toggle.click()
    page.wait_for_function("""() => {
      const root = document.querySelector('[data-page][data-archive-app]');
      const panel = root?.querySelector('[data-filter-panel]');
      return root?.dataset.workspaceMode === 'filter'
        && panel && !panel.hidden
        && root.getAnimations({ subtree: true }).every(animation =>
          animation.playState !== 'running' && animation.playState !== 'pending'
        );
    }""")
    draft_checkbox = page.get_by_label("续播")
    assert draft_checkbox.is_checked()
    draft_checkbox.uncheck()
    assert root.get_attribute("data-workspace-mode") == "filter"
    assert toggle.get_attribute("aria-expanded") == "true"
    filter_list_scroll = page.evaluate("window.scrollY")

    page.evaluate("""() => {
      const audit = window.__plan60HistoryAudit = {
        calls: { pushState: 0, replaceState: 0, back: 0, focus: 0, scrollTo: 0 },
        events: { popstate: 0 },
        originals: { focus: HTMLElement.prototype.focus, scrollTo: window.scrollTo },
      };
      for (const method of ['pushState', 'replaceState', 'back']) {
        const original = History.prototype[method];
        History.prototype[method] = function(...args) {
          audit.calls[method] += 1;
          return original.apply(this, args);
        };
      }
      HTMLElement.prototype.focus = function(...args) {
        audit.calls.focus += 1;
        return audit.originals.focus.apply(this, args);
      };
      window.scrollTo = (...args) => {
        audit.calls.scrollTo += 1;
        return audit.originals.scrollTo.apply(window, args);
      };
      window.addEventListener('popstate', () => audit.events.popstate += 1);
    }""")
    page.go_forward()
    page.wait_for_function("""() => {
      const root = document.querySelector('[data-page][data-archive-app]');
      const detail = document.querySelector('[data-detail-panel]');
      const filter = document.querySelector('[data-filter-panel]');
      return location.hash === '#bgm-101'
        && root?.dataset.workspaceMode === 'detail'
        && detail && !detail.hidden
        && filter?.hidden === true;
    }""")
    forward_events = page.evaluate("window.__plan60HistoryAudit.events")
    # Archive detail traversal changes both query (occ) and fragment. Its
    # restored UI is driven by popstate; hashchange is not a product contract.
    assert forward_events == {"popstate": 1}, forward_events
    assert page.url == detail_url
    assert page.evaluate("history.state") == detail_state
    assert page.evaluate("history.length") == detail_history_length
    assert page.evaluate("window.__plan60HistoryAudit.calls") == {
        "pushState": 0,
        "replaceState": 0,
        "back": 0,
        "focus": 0,
        "scrollTo": 0,
    }
    assert page.locator("[data-detail-panel] .detail-id").inner_text() == (
        "条目 101"
    )
    assert root.locator("[data-filter-panel]").is_hidden()
    assert toggle.get_attribute("aria-expanded") == "false"

    page.go_back()
    page.wait_for_function(
        "!location.hash"
        " && document.querySelector('[data-page][data-archive-app]')"
        "?.dataset.workspaceMode === 'scope'"
        " && document.querySelector('[data-detail-panel]')?.hidden === true"
    )
    assert page.url == list_url
    assert page.evaluate("history.state") == list_state
    page.wait_for_function("""() => {
      const events = window.__plan60HistoryAudit?.events;
      return events?.popstate === 2;
    }""")
    assert page.evaluate("history.length") == detail_history_length
    page.wait_for_function(
        "target => Math.abs(window.scrollY - target) <= 1",
        arg=filter_list_scroll,
    )
    calls = page.evaluate("window.__plan60HistoryAudit.calls")
    assert {name: calls[name] for name in ("pushState", "replaceState", "back")} == {
        "pushState": 0,
        "replaceState": 0,
        "back": 0,
    }
    if page_kind == "archive":
        assert "RANGE / 2026—2026" in root.locator(
            "[data-archive-scope-label]"
        ).inner_text()
    assert root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    ) == applied_keys
    toggle.click()
    assert page.get_by_label("续播").is_checked()
    assert root.get_attribute("data-workspace-mode") == "filter"
    assert toggle.get_attribute("aria-expanded") == "true"


def _assert_no_root_motion_or_black_overlay(page: Page) -> None:
    state = page.evaluate(
        """() => {
          const nearBlack = (style) => {
            const match = style.backgroundColor.match(/\\d+/g)?.map(Number) || [];
            return match.length >= 3 && Math.max(...match.slice(0, 3)) < 16;
          };
          return {
            htmlAnimations: document.documentElement.getAnimations().length,
            bodyAnimations: document.body.getAnimations().length,
            rootAnimations: [...document.querySelectorAll('[data-page]')]
              .reduce((count, node) => count + node.getAnimations().length, 0),
            blackOverlay: [...document.body.querySelectorAll('*')].some((node) => {
              const style = getComputedStyle(node);
              const rect = node.getBoundingClientRect();
              return style.position === 'fixed'
                && rect.width >= innerWidth * .95
                && rect.height >= innerHeight * .95
                && nearBlack(style);
            }),
          };
        }"""
    )
    assert state == {
        "htmlAnimations": 0,
        "bodyAnimations": 0,
        "rootAnimations": 0,
        "blackOverlay": False,
    }


def test_mobile_menu_keeps_clearance_throughout_entry(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    # Click and sample in one task. A later automation call can already miss
    # frame zero, where the menu is closest to its trigger.
    gaps = motion_page.locator("[data-mobile-menu-toggle]").evaluate("""trigger => {
      trigger.click();
      const menu = document.querySelector("[data-mobile-menu]");
      const animation = menu.getAnimations()
        .find(a => a.animationName === "browse-popover-in");
      animation.pause();
      return [0, .25, .5, .75, 1].map(fraction => {
        animation.currentTime = fraction * animation.effect.getTiming().duration;
        return menu.getBoundingClientRect().top
          - trigger.getBoundingClientRect().bottom;
      });
    }""")
    assert all(4 <= gap <= 14 for gap in gaps), gaps


def test_mobile_menu_is_anchored_without_fullscreen_overlay(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    toggle = motion_page.locator("[data-mobile-menu-toggle]")
    assert toggle.is_visible()
    toggle.click()
    menu = motion_page.locator("[data-mobile-menu]")
    assert menu.is_visible()
    state = menu.evaluate(
        """menu => {
          const rect = menu.getBoundingClientRect();
          const trigger = document.querySelector('[data-mobile-menu-toggle]');
          const triggerRect = trigger.getBoundingClientRect();
          const hit = document.elementFromPoint(
            rect.left + rect.width / 2,
            rect.top + rect.height / 2,
          );
          return {
            width: rect.width,
            gap: rect.top - triggerRect.bottom,
            rightDelta: Math.abs(rect.right - triggerRect.right),
            withinViewport: rect.left >= 0 && rect.right <= innerWidth
              && rect.top >= 0 && rect.bottom <= innerHeight,
            hitMenu: hit === menu || menu.contains(hit),
          };
        }"""
    )
    assert 4 <= state["gap"] <= 14, state
    assert state["width"] <= 225, state
    assert state["rightDelta"] <= 2, state
    assert state["withinViewport"] is True
    assert state["hitMenu"] is True
    assert menu.get_by_role("link", name="档案", exact=True).is_visible()
    assert menu.get_by_role("link", name="Archive", exact=True).count() == 0
    _assert_no_root_motion_or_black_overlay(motion_page)


def test_mobile_menu_second_trigger_activation_closes_and_stays_closed(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    toggle = motion_page.locator("[data-mobile-menu-toggle]")
    menu = motion_page.locator("[data-mobile-menu]")
    motion_page.evaluate("""() => {
      const toggle = document.querySelector('[data-mobile-menu-toggle]');
      const menu = document.querySelector('[data-mobile-menu]');
      const trace = window.__menuTrace = [];
      const record = (type, event) => trace.push({
        type,
        eventState: event?.newState ?? null,
        open: menu.matches(':popover-open'),
        dataOpen: menu.dataset.menuOpen,
        expanded: toggle.getAttribute('aria-expanded'),
        focus: document.activeElement?.getAttribute('data-mobile-menu-toggle')
          !== null ? 'toggle'
          : document.activeElement?.closest('[data-mobile-menu]') ? 'menu'
          : document.activeElement?.tagName ?? null,
      });
      document.addEventListener('pointerdown', event => {
        if (event.target === toggle) record('document-pointerdown-capture', event);
      }, true);
      toggle.addEventListener(
        'pointerdown', event => record('trigger-pointerdown', event), true,
      );
      toggle.addEventListener(
        'click', event => record('trigger-click-capture', event), true,
      );
      menu.addEventListener(
        'beforetoggle', event => record('menu-beforetoggle', event),
      );
      menu.addEventListener('toggle', event => record('menu-toggle', event));
    }""")

    toggle.click()
    assert menu.is_visible()
    assert not menu.evaluate("node => node.contains(document.activeElement)")
    motion_page.wait_for_function("""() => new Promise(resolve => {
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    })""")
    toggle.click()
    motion_page.wait_for_function("""() => new Promise(resolve => {
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    })""")

    state = motion_page.evaluate("""() => {
      const toggle = document.querySelector('[data-mobile-menu-toggle]');
      const menu = document.querySelector('[data-mobile-menu]');
      return {
        mode: menu.dataset.menuMode,
        open: menu.matches(':popover-open'),
        visible: menu.getClientRects().length > 0
          && getComputedStyle(menu).visibility !== 'hidden',
        dataOpen: menu.dataset.menuOpen,
        expanded: toggle.getAttribute('aria-expanded'),
        focusOnToggle: document.activeElement === toggle,
        trace: window.__menuTrace,
      };
    }""")
    assert state["open"] is False, json.dumps(state, ensure_ascii=False)
    assert state["visible"] is False, json.dumps(state, ensure_ascii=False)
    assert state["dataOpen"] == "false", json.dumps(state, ensure_ascii=False)
    assert state["expanded"] == "false", json.dumps(state, ensure_ascii=False)
    assert state["focusOnToggle"] is True, json.dumps(state, ensure_ascii=False)
    assert [
        (entry["type"], entry["eventState"])
        for entry in state["trace"]
        if entry["type"] in {"menu-beforetoggle", "menu-toggle"}
    ] == [
        ("menu-beforetoggle", "open"),
        ("menu-toggle", "open"),
        ("menu-beforetoggle", "closed"),
        ("menu-toggle", "closed"),
    ], json.dumps(state["trace"], ensure_ascii=False)

    toggle.click()
    assert menu.is_visible()
    assert not menu.evaluate("node => node.contains(document.activeElement)")
    toggle.focus()
    motion_page.keyboard.press("Enter")
    motion_page.wait_for_function("""() => new Promise(resolve => {
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    })""")
    assert menu.is_hidden()
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )
    motion_page.keyboard.press("Enter")
    assert menu.is_visible()
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )
    motion_page.keyboard.press("Escape")
    motion_page.wait_for_function("""() => new Promise(resolve => {
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    })""")
    assert menu.is_hidden()
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )
    motion_page.keyboard.press("Space")
    assert menu.is_visible()
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )
    menu.get_by_role("link", name="档案", exact=True).click()
    motion_page.wait_for_url("**/archive/index.html")
    assert menu.is_hidden()
    assert motion_page.locator("[data-mobile-menu-toggle]").get_attribute(
        "aria-expanded"
    ) == "false"


def test_mobile_menu_fallback_second_activation_and_escape_focus(
    motion_page: Page,
    site_server: str,
) -> None:
    def without_native_popover(route: Route) -> None:
        response = route.fetch()
        body = response.text().replace(' popover="auto"', "", 1)
        assert body != response.text()
        route.fulfill(response=response, body=body)

    motion_page.route("**/2026-07/index.html", without_native_popover)
    _open_quarter(motion_page, site_server)
    toggle = motion_page.locator("[data-mobile-menu-toggle]")
    menu = motion_page.locator("[data-mobile-menu]")

    toggle.click()
    assert menu.is_visible()
    assert menu.get_attribute("data-menu-mode") == "fallback"
    toggle.click()
    assert menu.is_hidden()
    assert menu.get_attribute("data-menu-open") == "false"
    assert toggle.get_attribute("aria-expanded") == "false"
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )

    toggle.click()
    assert menu.is_visible()
    motion_page.keyboard.press("Escape")
    assert menu.is_hidden()
    assert menu.get_attribute("data-menu-open") == "false"
    assert toggle.get_attribute("aria-expanded") == "false"
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )


@pytest.mark.parametrize("page_kind", ["quarter", "archive"])
def test_mobile_browse_first_screen_keeps_scope_and_actions(
    motion_page: Page,
    site_server: str,
    page_kind: str,
) -> None:
    path = "2026-07/index.html" if page_kind == "quarter" else "archive/index.html"
    motion_page.set_default_timeout(20000)
    motion_page.goto(f"{site_server}/{path}")
    motion_page.wait_for_function(
        "document.querySelector('[data-results-summary]')?.textContent.includes(' / ')"
    )
    root = motion_page.locator(f'[data-page="{page_kind}"][data-archive-app]')
    initial_keys = root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    )

    for width, height in ((390, 844), (360, 800)):
        motion_page.set_viewport_size({"width": width, "height": height})
        motion_page.emulate_media(
            reduced_motion="reduce" if width == 360 else "no-preference"
        )
        motion_page.evaluate("scrollTo(0, 0)")
        geometry = motion_page.evaluate("""() => {
          const visible = node => node.getClientRects().length
            && getComputedStyle(node).visibility !== 'hidden';
          const root = document.querySelector('[data-archive-app]');
          const rows = [...root.querySelectorAll('.subject-row')].filter(visible);
          const controls = [...document.querySelectorAll(`
            [data-mobile-menu-toggle], .quarter-nav a, .quarter-nav button,
            .scope-tabs button, .archive-selector .select-trigger,
            .browser-controls button, .browser-controls input,
            .archive-browser__toolbar button`)].filter(visible);
          const search = root.querySelector('[data-search]').getBoundingClientRect();
          const cover = rows[0].querySelector('.subject-row__cover')
            .getBoundingClientRect();
          return {
            firstTop: rows[0].getBoundingClientRect().top,
            h1Visible: visible(root.querySelector('h1')),
            pageWidth: document.documentElement.scrollWidth,
            searchWidth: search.width,
            controls: controls.map(node => {
              const rect = node.getBoundingClientRect();
              const hit = document.elementFromPoint(
                rect.left + rect.width / 2, rect.top + rect.height / 2
              );
              const text = node.innerText
                || node.getAttribute('aria-label') || 'search';
              return {text,
                x: rect.x, width: rect.width, height: rect.height,
                unobscured: hit === node || node.contains(hit)};
            }),
            coverRatio: cover.width / cover.height,
          };
        }""")
        assert 0 < geometry["firstTop"] < (
            380 if page_kind == "quarter" else 520
        ), geometry
        assert geometry["h1Visible"] is True
        assert geometry["pageWidth"] <= width
        assert geometry["searchWidth"] >= 180
        assert abs(geometry["coverRatio"] - 2 / 3) < 0.01
        for control in geometry["controls"]:
            assert control["height"] >= 44, control
            assert control["width"] >= 44, control
            assert control["x"] >= 0, control
            assert control["x"] + control["width"] <= width + 1, control
            assert control["unobscured"] is True, control
        assert root.locator(".subject-row:visible").evaluate_all(
            "nodes => nodes.map(node => node.dataset.recordKey)"
        ) == initial_keys
        if page_kind == "quarter":
            assert len(initial_keys) == 26
            assert root.locator("[data-pager]").is_hidden()
            assert root.locator(".page-size").is_hidden()
        else:
            assert len(initial_keys) == 20
            assert root.locator("[data-page-size] .select-trigger").inner_text() == "20"
            assert root.locator("[data-pager]").is_visible()
            assert root.locator("[data-archive-scope-label]").inner_text() == (
                "YEAR / 2026"
            )

    menu_toggle = motion_page.locator("[data-mobile-menu-toggle]")
    menu_toggle.click()
    menu = motion_page.locator("[data-mobile-menu]")
    assert menu.is_visible()
    assert menu.get_by_role(
        "link", name="档案", exact=True
    ).is_visible()
    motion_page.keyboard.press("Escape")
    menu.wait_for(state="hidden")
    assert menu_toggle.get_attribute("aria-expanded") == "false"
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-mobile-menu-toggle]')"
    )
    if page_kind == "quarter":
        root.locator("[data-quarter-selector]").click()
        assert root.locator("[data-quarter-sheet]").is_visible()
        root.locator("[data-quarter-sheet-close]").click()
        assert root.locator("[data-quarter-sheet]").is_hidden()
    else:
        root.locator("[data-archive-year-select] .select-trigger").click()
        assert root.locator("[data-archive-year-select] [role='listbox']").is_visible()
        motion_page.keyboard.press("Escape")
        root.locator('[data-scope-choice="range"]').click()
        assert root.locator("[data-archive-from]").is_visible()
        assert root.locator("[data-range-apply]").is_visible()
        assert motion_page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth"
        )
        root.locator('[data-scope-choice="year"]').click()
        motion_page.wait_for_function(
            "document.querySelector('[data-results-summary]')"
            "?.textContent.includes(' / ')"
        )

    root.locator("[data-filter-toggle]").focus()
    motion_page.keyboard.press("Tab")
    assert root.locator("[data-sort-toggle]").evaluate(
        "node => node === document.activeElement && node.matches(':focus-visible')"
    )
    assert root.locator("[data-sort-toggle]").evaluate(
        "node => parseFloat(getComputedStyle(node).outlineWidth) >= 3"
    )
    assert root.locator("[data-filter-toggle]").evaluate(
        "node => parseFloat(getComputedStyle(node).transitionDuration) <= 0.001"
    )
    search = root.locator("[data-search]")
    search.fill("303")
    assert root.locator(".subject-row:visible").count() == 1
    search.fill("")
    assert root.locator(".subject-row:visible").evaluate_all(
        "nodes => nodes.map(node => node.dataset.recordKey)"
    ) == initial_keys
    motion_page.evaluate("""() => {
      scrollTo(0, 0);
      window.__compactRows = [...document.querySelectorAll('.subject-row')];
      window.__compactFirstTop = document.querySelector('.subject-row')
        .getBoundingClientRect().top;
    }""")
    root.locator(".subject-row:visible [data-open-subject]").first.click()
    detail = root.locator("[data-detail-panel]")
    detail.wait_for(state="visible")
    assert detail.bounding_box()["width"] >= 358
    motion_page.go_back()
    detail.wait_for(state="hidden")
    root.locator("[data-filter-toggle]").click()
    assert root.locator("[data-filter-panel]").is_visible()
    motion_page.get_by_role("button", name="关闭筛选").click()
    assert root.get_attribute("data-workspace-mode") == "scope"
    motion_page.wait_for_function("Math.abs(scrollY) <= 2")
    assert motion_page.evaluate("""() => {
      const rows = [...document.querySelectorAll('.subject-row')];
      const topDelta = rows[0].getBoundingClientRect().top - window.__compactFirstTop;
      return rows.every((row, index) => row === window.__compactRows[index])
        && rows.length === window.__compactRows.length
        && Math.abs(topDelta) <= 1;
    }""")


def test_grid_list_motion_has_shared_geometry_in_chromium_and_webkit(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.evaluate("""() => {
      const probe = window.__viewMotionStarts = {
        row: 0, cover: 0, content: 0, score: 0,
      };
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (this.matches('.subject-row')) probe.row += 1;
        if (this.classList.contains('subject-row__cover')) probe.cover += 1;
        if (this.classList.contains('subject-row__content')) probe.content += 1;
        if (this.classList.contains('subject-row__score')) probe.score += 1;
        return animate.apply(this, args);
      };
    }""")
    motion_page.locator('[data-view-mode="list"]').click()
    state = motion_page.evaluate(
        """() => {
          const root = document.querySelector(
            '[data-page="quarter"][data-archive-app]'
          );
          const list = root.querySelector('[data-list-section="tv"] .result-list');
          const row = list.querySelector('.subject-row');
          const cover = row.querySelector('.subject-row__cover');
          return {
            mode: root.getAttribute('data-view-mode'),
            columns: getComputedStyle(list).gridTemplateColumns.split(' ').length,
            rowAnimations: row.getAnimations().length,
            coverAnimations: cover.getAnimations().length,
            contentAnimations: row.querySelector('.subject-row__content')
              .getAnimations().length,
            scoreAnimations: row.querySelector('.subject-row__score')
              .getAnimations().length,
            motionStarts: window.__viewMotionStarts,
          };
        }"""
    )
    assert state["mode"] == "list", state
    assert state["columns"] == 1
    assert state["rowAnimations"] > 0 or state["motionStarts"]["row"] > 0, state
    assert state["coverAnimations"] > 0 or state["motionStarts"]["cover"] > 0, state
    assert state["contentAnimations"] > 0 or state["motionStarts"]["content"] > 0, state
    assert state["scoreAnimations"] > 0 or state["motionStarts"]["score"] > 0, state
    _assert_no_root_motion_or_black_overlay(motion_page)

    motion_page.wait_for_timeout(320)
    assert motion_page.locator('[data-view-mode="grid"]').is_visible()
    motion_page.locator('[data-view-mode="grid"]').click()
    grid_state = motion_page.evaluate(
        """() => {
          const root = document.querySelector(
            '[data-page="quarter"][data-archive-app]'
          );
          const list = root.querySelector('[data-list-section="tv"] .result-list');
          const row = list.querySelector('.subject-row');
          return {
            mode: root.getAttribute('data-view-mode'),
            columns: getComputedStyle(list).gridTemplateColumns.split(' ').length,
            animations: row.getAnimations().length
              + row.querySelector('.subject-row__cover').getAnimations().length,
          };
        }"""
    )
    assert grid_state["mode"] == "grid", grid_state
    assert grid_state["columns"] == 2
    assert grid_state["animations"] > 0, grid_state
    _assert_no_root_motion_or_black_overlay(motion_page)


@pytest.mark.parametrize("reduced_motion", ["no-preference", "reduce"])
@pytest.mark.parametrize("page_kind", ["quarter", "archive"])
def test_search_updates_in_place_without_result_motion(
    motion_page: Page,
    site_server: str,
    reduced_motion: str,
    page_kind: str,
) -> None:
    motion_page.set_viewport_size({"width": 390, "height": 844})
    if page_kind == "quarter":
        _open_quarter(motion_page, site_server)
        subject_id = "101"
    else:
        motion_page.set_default_timeout(20000)
        motion_page.set_default_navigation_timeout(20000)
        motion_page.goto(f"{site_server}/archive/index.html?year=2026")
        motion_page.wait_for_function(
            "document.querySelector('[data-results-summary]')"
            "?.textContent.includes('条播出记录')"
        )
        subject_id = "303"
    motion_page.emulate_media(reduced_motion=reduced_motion)
    row = motion_page.locator(f'[data-subject-id="{subject_id}"]').first
    row.evaluate("node => { node.dataset.searchIdentity = 'stable'; }")
    motion_page.evaluate("""() => {
      const probe = window.__searchMotionProbe = {
        animationScans: 0, animationsStarted: 0,
      };
      const getAnimations = Element.prototype.getAnimations;
      Element.prototype.getAnimations = function(...args) {
        if (this.closest?.('[data-record-key]')) probe.animationScans += 1;
        return getAnimations.apply(this, args);
      };
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (this.closest?.('[data-record-key]')) probe.animationsStarted += 1;
        return animate.apply(this, args);
      };
    }""")

    search = motion_page.locator("[data-search]")
    search.fill(subject_id)
    assert motion_page.locator(".subject-row:not([hidden])").evaluate_all(
        "nodes => nodes.map(node => node.dataset.subjectId)"
    ) == [subject_id]
    assert motion_page.locator(
        f'[data-subject-id="{subject_id}"]'
    ).first.get_attribute("data-search-identity") == "stable"
    assert motion_page.evaluate(
        "document.activeElement === document.querySelector('[data-search]')"
    )
    assert motion_page.evaluate("window.__searchMotionProbe") == {
        "animationScans": 0,
        "animationsStarted": 0,
    }


def test_media_collection_motion_stays_inside_results(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.locator('[data-media-mode="movie"]').click()
    state = motion_page.evaluate(
        """() => ({
          regionAnimations: document.querySelector('[data-list-sections]')
            .getAnimations().length,
          rowAnimations: document.querySelector(
            '[data-list-sections] .subject-row:not([hidden])'
          )
            .getAnimations().length,
          headerAnimations: document.querySelector('header.site-header')
            .getAnimations().length,
          controlAnimations: document.querySelector('.browser-controls')
            .getAnimations().length,
        })"""
    )
    assert state["regionAnimations"] > 0, state
    assert state["rowAnimations"] > 0, state
    assert state["headerAnimations"] == 0, state
    assert state["controlAnimations"] == 0, state
    _assert_no_root_motion_or_black_overlay(motion_page)


@pytest.mark.parametrize("viewport", [(393, 852), (1280, 900)])
@pytest.mark.parametrize("reduced_motion", ["no-preference", "reduce"])
def test_quarter_navigation_keeps_native_default_and_arrival_feedback(
    motion_page: Page,
    site_server: str,
    viewport: tuple[int, int],
    reduced_motion: str,
) -> None:
    motion_page.add_init_script("""(() => {
      const key = '__plan50-nav-observation';
      const originalSetTimeout = window.setTimeout.bind(window);
      const originalGetItem = Storage.prototype.getItem;
      window.__plan50NavCurrent = null;
      window.__plan50ArrivalAnimations = 0;
      window.__plan50MotionTokenReads = [];
      Storage.prototype.getItem = function(storageKey) {
        const value = originalGetItem.call(this, storageKey);
        if (storageKey === 'bsb-quarter-motion') {
          window.__plan50MotionTokenReads.push(value);
        }
        return value;
      };
      window.setTimeout = (callback, delay, ...args) => {
        if (window.__plan50NavCurrent && Number(delay) >= 80) {
          window.__plan50NavCurrent.longTimers.push(Number(delay));
        }
        return originalSetTimeout(callback, delay, ...args);
      };
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (this.closest?.('[data-page="quarter"] [data-record-key]')) {
          window.__plan50ArrivalAnimations += 1;
        }
        return animate.apply(this, args);
      };
      document.addEventListener('click', event => {
        const link = event.target.closest?.(
          'a[data-quarter-prev], a[data-quarter-next], a[data-quarter-option]'
        );
        if (!link || event.button !== 0 || event.metaKey || event.ctrlKey
          || event.shiftKey || event.altKey) return;
        const observation = {
          href: link.href,
          clickEpochMs: Date.now(),
          defaultPrevented: null,
          longTimers: [],
              button: event.button,
              detail: event.detail,
              isTrusted: event.isTrusted,
        };
        window.__plan50NavCurrent = observation;
        sessionStorage.setItem(key, JSON.stringify(observation));
        queueMicrotask(() => {
          observation.defaultPrevented = event.defaultPrevented;
          sessionStorage.setItem(key, JSON.stringify(observation));
          window.__plan50NavCurrent = null;
        });
      }, true);
    })();""")
    motion_page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    motion_page.emulate_media(reduced_motion=reduced_motion)
    _open_quarter(motion_page, site_server)

    def activate(
        selector: str,
        expected_path: str,
        *,
        via_enter: bool = False,
    ) -> dict[str, object]:
        link = motion_page.locator(selector)
        if via_enter:
            link.focus()
            motion_page.keyboard.press("Enter")
        else:
            link.click()
        motion_page.wait_for_url(f"**{expected_path}")
        motion_page.wait_for_load_state("load")
        motion_page.wait_for_function(
            "document.querySelector('[data-results-summary]')"
            "?.textContent.trim().length > 0"
        )
        state = motion_page.evaluate("""() => {
          const observation = JSON.parse(sessionStorage.getItem(
            '__plan50-nav-observation'
          ) || 'null');
          const navigation = performance.getEntriesByType('navigation')[0];
          return {
            observation,
            clickToRequestStartMs: observation && navigation
              ? performance.timeOrigin + navigation.requestStart
                - observation.clickEpochMs
              : null,
            arrivalAnimations: window.__plan50ArrivalAnimations,
            appToken: sessionStorage.getItem('bsb-quarter-motion'),
                tokenReads: window.__plan50MotionTokenReads,
                reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches,
                geometryCandidates: window.BsbArchive.captureResultGeometry(
                  document.querySelector('[data-page="quarter"][data-archive-app]')
                ).size,
          };
        }""")
        assert state["observation"]["href"].endswith(expected_path), state
        assert state["observation"]["defaultPrevented"] is False, state
        assert state["observation"]["longTimers"] == [], state
        assert state["clickToRequestStartMs"] is not None, state
        assert state["appToken"] is None, state
        assert state["geometryCandidates"] > 0, state
        if reduced_motion == "reduce":
            assert state["arrivalAnimations"] == 0, state
        else:
            assert state["arrivalAnimations"] > 0, (
                f"observation={state['observation']!r}, "
                f"tokenReads={state['tokenReads']!r}, "
                f"geometryCandidates={state['geometryCandidates']}, "
                f"prefersReducedMotion={state['reducedMotion']}"
            )
        _assert_no_root_motion_or_black_overlay(motion_page)
        return state

    activate("[data-quarter-prev]", "/2026-04/index.html")
    activate("[data-quarter-next]", "/2026-07/index.html", via_enter=True)
    motion_page.locator("[data-quarter-selector]").click()
    activate('[data-quarter-option="2026-04"]', "/2026-04/index.html")
    motion_page.go_back()
    motion_page.wait_for_url("**/2026-07/index.html")
    assert motion_page.locator('[data-page="quarter"][data-archive-app]').get_attribute(
        "data-quarter"
    ) == "2026-07"


def test_rapid_quarter_activation_keeps_one_native_navigation(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.goto(f"{site_server}/2026-04/index.html")
    motion_page.wait_for_selector(".subject-row")
    target_url = f"{site_server}/2026-07/index.html"
    history_length = motion_page.evaluate("history.length")
    motion_page.evaluate(
        "sessionStorage.setItem('__plan50-history-before', String(history.length))"
    )
    target_requests: list[str] = []
    motion_page.on(
        "request",
        lambda request: target_requests.append(request.url)
        if request.url == target_url
        else None,
    )

    motion_page.evaluate("""() => {
      const link = document.querySelector('[data-quarter-next]');
      link.click();
      link.click();
    }""")
    motion_page.wait_for_function(
        "location.pathname === '/2026-07/index.html'",
        timeout=20000,
    )
    motion_page.wait_for_selector('[data-page="quarter"][data-archive-app]')
    motion_page.wait_for_load_state("networkidle")

    assert motion_page.url == target_url
    assert target_requests, target_requests
    assert motion_page.evaluate(
        "history.length - Number(sessionStorage.getItem('__plan50-history-before'))"
    ) == 1
    assert history_length == motion_page.evaluate(
        "Number(sessionStorage.getItem('__plan50-history-before'))"
    )
    motion_page.go_back()
    motion_page.wait_for_url("**/2026-04/index.html")
    assert motion_page.locator(
        '[data-page="quarter"][data-archive-app]'
    ).get_attribute("data-quarter") == "2026-04"


def test_quarter_navigation_ignores_modified_and_nonlocal_clicks(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.emulate_media(reduced_motion="no-preference")
    results = motion_page.evaluate("""() => {
      const link = document.querySelector('[data-quarter-prev]');
      const originalHref = link.href;
      const originalTarget = link.getAttribute('target');
      const originalDownload = link.getAttribute('download');
      const run = overrides => {
        sessionStorage.removeItem('bsb-quarter-motion');
        const event = {
          target: { closest: selector => link.matches(selector) ? link : null },
          button: 0,
          defaultPrevented: false,
          metaKey: false,
          ctrlKey: false,
          shiftKey: false,
          altKey: false,
          preventDefault() { this.defaultPrevented = true; },
          ...overrides,
        };
        window.BsbArchive.prepareQuarterDeparture(event);
        return {
          defaultPrevented: event.defaultPrevented,
          token: sessionStorage.getItem('bsb-quarter-motion'),
        };
      };
      const cases = {};
      cases.primary = run({});
      cases.keyboard = run({ button: -1, detail: 0 });
      cases.alreadyPrevented = run({ defaultPrevented: true });
      cases.middle = run({ button: 1 });
      for (const modifier of ['metaKey', 'ctrlKey', 'shiftKey', 'altKey']) {
        cases[modifier] = run({ [modifier]: true });
      }
      link.target = '_blank';
      cases.blankTarget = run({});
      link.target = 'named-context';
      cases.namedTarget = run({});
      link.removeAttribute('target');
      const base = document.createElement('base');
      base.target = '_blank';
      document.head.append(base);
      cases.baseTarget = run({});
      base.remove();
      link.setAttribute('download', 'quarter.html');
      cases.download = run({});
      link.removeAttribute('download');
      link.href = 'https://example.invalid/2026-04/index.html';
      cases.external = run({});
      link.href = location.href;
      cases.sameQuarter = run({});
      link.href = originalHref;
      const originalSetItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key, value) {
        if (key === 'bsb-quarter-motion') throw new Error('storage unavailable');
        return originalSetItem.call(this, key, value);
      };
      cases.storageUnavailable = run({});
      Storage.prototype.setItem = originalSetItem;
      if (originalTarget === null) link.removeAttribute('target');
      else link.setAttribute('target', originalTarget);
      if (originalDownload === null) link.removeAttribute('download');
      else link.setAttribute('download', originalDownload);
      link.href = originalHref;
      return cases;
    }""")
    assert results["primary"]["defaultPrevented"] is False
    assert results["primary"]["token"] is not None
    assert results["keyboard"]["defaultPrevented"] is False
    assert results["keyboard"]["token"] is not None
    for name in (
        "alreadyPrevented", "middle", "metaKey", "ctrlKey", "shiftKey",
        "altKey", "blankTarget", "namedTarget", "baseTarget", "download", "external",
        "sameQuarter", "storageUnavailable",
    ):
        assert results[name]["defaultPrevented"] is (name == "alreadyPrevented"), name
        assert results[name]["token"] is None, name


def test_quarter_arrival_rejects_expired_and_wrong_target_tokens(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.emulate_media(reduced_motion="no-preference")
    result = motion_page.evaluate("""() => {
      const root = document.querySelector('[data-page="quarter"][data-archive-app]');
      const originalAnimate = Element.prototype.animate;
      let animationsStarted = 0;
      Element.prototype.animate = function(...args) {
        animationsStarted += 1;
        return originalAnimate.apply(this, args);
      };
      const apply = (to, timestamp) => {
        sessionStorage.setItem('bsb-quarter-motion', JSON.stringify({
          from: '2026-04', to, direction: 'next', timestamp,
        }));
        return {
          played: window.BsbArchive.playQuarterArrival(root),
          token: sessionStorage.getItem('bsb-quarter-motion'),
        };
      };
      const expired = apply(root.dataset.quarter, Date.now() - 10001);
      const wrongTarget = apply('2026-04', Date.now());
      Element.prototype.animate = originalAnimate;
      return { expired, wrongTarget, animationsStarted };
    }""")
    assert result == {
        "expired": {"played": False, "token": None},
        "wrongTarget": {"played": False, "token": None},
        "animationsStarted": 0,
    }


def test_quarter_blank_target_keeps_native_new_tab_navigation(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    link = motion_page.locator("[data-quarter-prev]")
    link.evaluate("element => { element.target = '_blank'; }")
    with motion_page.expect_popup() as popup_info:
        link.click()
    popup = popup_info.value
    popup.wait_for_load_state("load")
    popup.wait_for_selector('[data-page="quarter"][data-archive-app]')
    assert popup.locator(
        '[data-page="quarter"][data-archive-app]'
    ).get_attribute("data-quarter") == "2026-04"
    assert motion_page.url.endswith("/2026-07/index.html")
    assert motion_page.evaluate(
        "sessionStorage.getItem('bsb-quarter-motion')"
    ) is None
    assert popup.evaluate("sessionStorage.getItem('bsb-quarter-motion')") is None


def test_reduced_motion_remains_a_direct_path(
    motion_page: Page,
    site_server: str,
) -> None:
    _open_quarter(motion_page, site_server)
    motion_page.emulate_media(reduced_motion="reduce")
    motion_page.evaluate("""() => {
      const probe = window.__reducedMotionWork = {
        enabled: true, geometryReads: 0, animationScans: 0, animationsStarted: 0,
      };
      const rect = Element.prototype.getBoundingClientRect;
      Element.prototype.getBoundingClientRect = function() {
        if (probe.enabled && this.closest('[data-record-key]')) {
          probe.geometryReads += 1;
        }
        return rect.call(this);
      };
      const getAnimations = Element.prototype.getAnimations;
      Element.prototype.getAnimations = function(...args) {
        if (probe.enabled && this.closest('[data-archive-app]')) {
          probe.animationScans += 1;
        }
        return getAnimations.apply(this, args);
      };
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (probe.enabled) probe.animationsStarted += 1;
        return animate.apply(this, args);
      };
    }""")
    motion_page.locator('[data-view-mode="list"]').click()
    motion_page.locator('[data-media-mode="movie"]').click()
    work = motion_page.evaluate("""() => {
      const probe = window.__reducedMotionWork;
      probe.enabled = false;
      return {
        geometryReads: probe.geometryReads,
        animationScans: probe.animationScans,
        animationsStarted: probe.animationsStarted,
      };
    }""")
    state = motion_page.evaluate(
        """() => ({
          rowAnimations: [...document.querySelectorAll('.subject-row')]
            .reduce((count, node) => count + node.getAnimations().length, 0),
          resultRegionAnimations: document.querySelector('[data-list-sections]')
            .getAnimations().length,
        })"""
    )
    assert state == {"rowAnimations": 0, "resultRegionAnimations": 0}
    assert work == {
        "geometryReads": 0,
        "animationScans": 0,
        "animationsStarted": 0,
    }
