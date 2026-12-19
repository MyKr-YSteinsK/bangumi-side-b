"""Filter options keep their own usable space between the title and result button."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

PANEL = "[data-filter-panel]"
BODY = ".filter-panel__body"
APPLY = ".filter-apply-mobile"
TOGGLE = "[data-filter-toggle]"
CLOSE = "[data-filter-close]"


def _open_long(page: Page, site: Path, server: str, *, wrap: bool = True) -> Locator:
    catalog = json.loads((site / "data/catalog/2026.json").read_bytes())
    record = next(row for row in catalog["records"] if row["id"] == 303)
    record["allowed_tags"] = [f"样本{i:02d}" for i in range(48)]
    if wrap:
        record["allowed_tags"].append("long" * 27)
    page.route(
        "**/data/catalog/2026.json", lambda route: route.fulfill(json=catalog)
    )
    page.goto(f"{server}/archive/index.html?year=2026")
    expect(page.locator(".subject-row:visible").first).to_be_visible()
    page.locator(TOGGLE).click()
    panel = page.locator(PANEL)
    expect(panel.get_by_label("样本47")).to_be_visible()
    return panel


@pytest.mark.parametrize(
    ("width", "height"),
    [(360, 800), (393, 852), (667, 320), (768, 1024), (852, 393), (1280, 840)],
)
def test_filter_scroll_never_overlays_a_choice(
    motion_page: Page, mobile_site: Path, site_server: str, width: int, height: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": height})
    page.emulate_media(
        color_scheme="dark" if width in (360, 852) else "light",
        reduced_motion="reduce" if width == 360 else "no-preference",
    )
    if width < 768:
        page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
          for (const side of ['left', 'bottom', 'right', 'top'])
            document.documentElement.style.setProperty('--safe-area-' + side, '16px');
        })""")
    panel = _open_long(page, mobile_site, site_server)
    if width >= 768:
        panel.evaluate("p => p.scrollIntoView({block:'start', behavior:'instant'})")
    y = page.evaluate("scrollY")
    for fraction in (0, 0.5, 1):
        panel.locator(BODY).evaluate(
            "(el,f) => el.scrollTop = f * (el.scrollHeight - el.clientHeight)",
            fraction,
        )
        result = panel.evaluate("""p => {
          const rect = n => n.getBoundingClientRect();
          const body = p.querySelector('.filter-panel__body'), b = rect(body);
          const close = p.querySelector('[data-filter-close]');
          const submit = p.querySelector('.filter-apply-mobile');
          const options = [...body.querySelectorAll('.filter-option')];
          const fits = el => rect(el).top >= b.top - 1
            && rect(el).bottom <= b.bottom + 1;
          const visible = options.filter(fits);
          const hit = el => {
            const r = rect(el);
            const point = document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
            return el.contains(point);
          };
          const inset = innerWidth < 768 ? 16 : 0;
          return {
            rails: rect(close).top >= inset && rect(close).right <= innerWidth - inset
              && rect(close).bottom <= b.top
              && (innerWidth === 667
                ? rect(submit).bottom <= b.top && rect(close).right <= rect(submit).left
                : b.bottom <= rect(submit).top)
              && rect(submit).left >= inset
              && rect(submit).bottom <= innerHeight - inset,
            fits: body.scrollWidth <= body.clientWidth + 1
              && p.scrollHeight <= p.clientHeight + 1,
            hits: [close, submit, ...visible].every(hit),
            touch: innerWidth >= 768
              || [close, submit, ...visible].every(n => rect(n).height >= 44),
            visible: visible.length, last: fits(options.at(-1)),
          };
        }""")
        assert result["rails"] and result["fits"] and result["touch"], result
        assert result["visible"] and result["hits"], result
        if fraction == 1:
            assert result["last"]
        assert page.evaluate("scrollY") == y


@pytest.mark.parametrize(("width", "scale"), [(393, 100), (667, 100), (667, 200)])
def test_filter_tab_keeps_whole_label_in_view_both_ways(
    motion_page: Page, mobile_site: Path, site_server: str, width: int, scale: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": 320 if width == 667 else 852})
    page.emulate_media(reduced_motion="reduce")
    page.add_init_script(
        "document.addEventListener('DOMContentLoaded', () => "
        f"document.documentElement.style.fontSize = '{scale}%')"
    )
    panel = _open_long(page, mobile_site, site_server)
    close = panel.locator(CLOSE)
    expect(close).to_be_focused()
    y = page.evaluate("scrollY")
    for key in ("Tab", "Shift+Tab"):
        seen = []
        for _ in range(panel.locator(".filter-option").count() + 3):
            page.keyboard.press(key)
            choice = panel.evaluate("""p => {
              const option = document.activeElement.closest('.filter-option');
              if (!option) return null;
              const b = p.querySelector('.filter-panel__body').getBoundingClientRect();
              const r = option.getBoundingClientRect();
              return {name: document.activeElement.getAttribute('aria-label'),
                      visible: r.top >= b.top - 1 && r.bottom <= b.bottom + 1};
            }""")
            if choice:
                assert choice["visible"], (key, choice)
                seen.append(choice["name"])
        assert len(seen) == panel.locator(".filter-option").count()
        expect(close).to_be_focused()
        assert page.evaluate("scrollY") == y


def test_touch_selection_keeps_row_and_cancel_discards_changes(
    motion_browser: Browser, mobile_site: Path, site_server: str,
) -> None:
    page = motion_browser.new_page(
        viewport={"width": 360, "height": 800}, has_touch=True,
        service_workers="block", reduced_motion="reduce",
    )
    try:
        page.set_default_timeout(8000)
        panel = _open_long(page, mobile_site, site_server)
        before = page.url
        choice = panel.get_by_label("样本35")
        choice.evaluate("el => el.scrollIntoView({block:'center'})")
        top = choice.evaluate("el => el.getBoundingClientRect().top")
        for checked in (True, False, True):
            choice.tap()
            expect(choice).to_be_checked(checked=checked)
            current = choice.evaluate("el => el.getBoundingClientRect().top")
            assert abs(current - top) <= 2
            assert page.url == before
        panel.locator(CLOSE).tap()
        expect(page.locator(TOGGLE)).to_be_focused()
        assert page.url == before
        page.locator(TOGGLE).tap()
        expect(choice).not_to_be_checked()
        assert panel.locator(BODY).evaluate("el => el.scrollTop") == 0
        panel.get_by_label("样本47").tap()
        expect(panel.locator(APPLY)).to_have_text("显示 1 部")
        panel.locator(APPLY).tap()
        expect(page.locator(".subject-row:visible")).to_have_count(1)
        assert parse_qs(urlsplit(page.url).query)["tag"] == ["样本47"]
        page.go_back()
        expect(page).to_have_url(before)
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("width", [360, 393, 1280])
def test_option_search_stays_put_and_explains_empty_groups(
    motion_page: Page, mobile_site: Path, site_server: str, section: str, width: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(reduced_motion="reduce")
    if section == "archive":
        panel = _open_long(page, mobile_site, site_server)
        target = panel.get_by_label("样本03")
    else:
        page.goto(f"{site_server}/{section}/index.html")
        expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
        page.locator(TOGGLE).click()
        panel = page.locator(PANEL)
        target = panel.get_by_label("续播")
    search = panel.locator("[data-filter-option-search]")
    status = panel.get_by_role("status")
    search.focus()
    before = page.url
    count = panel.locator(APPLY).inner_text()
    top = search.evaluate("e => e.getBoundingClientRect().top")
    groups = panel.locator(".filter-group:visible")
    initial_groups = groups.count()
    assert initial_groups > 0
    for term in ("不存在的名称", "A" * 80):
        search.fill(term)
        expect(groups).to_have_count(0)
        expect(status).to_contain_text("没有匹配的选项")
        expect(search).to_be_focused()
        expect(panel.locator(APPLY)).to_have_text(count)
        assert abs(search.evaluate("e => e.getBoundingClientRect().top") - top) <= 1
        assert page.url == before
    search.fill("")
    expect(status).to_be_hidden()
    expect(groups).to_have_count(initial_groups)
    target.check()
    search.fill("没有这个词")
    expect(status).to_contain_text("仍显示已选项")
    expect(target).to_be_checked()
    expect(groups).to_have_count(1)
    target.uncheck()
    expect(search).to_be_focused()
    expect(groups).to_have_count(0)
    expect(status).not_to_contain_text("仍显示已选项")
    search.fill("")
    expect(groups).to_have_count(initial_groups)
    expect(panel.locator(APPLY)).to_have_text(count)


def _phone(browser: Browser, width: int, height: int, scale: int) -> Page:
    page = browser.new_page(
        viewport={"width": width, "height": height}, is_mobile=True, has_touch=True,
        device_scale_factor=3, service_workers="block", reduced_motion="reduce",
        color_scheme="dark" if scale == 200 else "light",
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


@pytest.mark.parametrize(
    ("width", "height", "scale"),
    [
        (667, 320, 200), (667, 375, 150),
        (852, 393, 100), (852, 393, 200), (852, 325, 150),
    ],
)
def test_short_filter_keeps_actions_and_last_choice_tappable(
    motion_browser: Browser, mobile_site: Path, site_server: str,
    width: int, height: int, scale: int,
) -> None:
    page = _phone(motion_browser, width, height, scale)
    try:
        panel = _open_long(page, mobile_site, site_server, wrap=False)
        expect(panel).to_have_attribute("aria-modal", "true")
        before = page.url
        for fraction in (0, 0.5, 1):
            result = panel.evaluate("""(p,f) => {
              const body = p.querySelector('.filter-panel__body');
              body.scrollTop = f * (body.scrollHeight - body.clientHeight);
              const b = body.getBoundingClientRect();
              const inset = innerWidth === 852 ? 59 : 16;
              const hit = n => {
                const r = n.getBoundingClientRect();
                return r.height >= 44 && r.width >= 44
                  && r.left >= inset && r.right <= innerWidth - inset
                  && n.contains(document.elementFromPoint(
                    r.x + r.width / 2, r.y + r.height / 2
                  ));
              };
              const actions = [...p.querySelectorAll(
                '[data-filter-close],[data-filter-workspace-clear],.filter-apply-mobile'
              )];
              const fits = n => {
                const r = n.getBoundingClientRect();
                return r.top >= b.top - 1 && r.bottom <= b.bottom + 1 && hit(n);
              };
              const opts = [...body.querySelectorAll('.filter-option')];
              return {
                actions: actions.length === 3 && actions.every(n => {
                  const r = n.getBoundingClientRect();
                  return hit(n) && r.top >= (inset === 59 ? 0 : 16)
                    && r.bottom <= b.top;
                }),
                safe: b.bottom <= innerHeight - (inset === 59 ? 21 : 16)
                  && body.scrollWidth <= body.clientWidth + 1
                  && p.scrollHeight <= p.clientHeight + 1,
                count: opts.filter(fits).length, last: fits(opts.at(-1)),
              };
            }""", fraction)
            assert result["actions"] and result["safe"] and result["count"], result
        assert result["last"]
        last = panel.locator(".filter-option").last
        count = last.locator(".filter-option__count").inner_text()
        last.tap()
        expect(last.locator("input")).to_be_checked()
        expect(panel.locator(APPLY)).to_have_text(f"显示 {count} 部")
        assert page.url == before
        panel.locator("[data-filter-workspace-clear]").tap()
        expect(panel.locator("input:checked")).to_have_count(0)
        panel.locator(CLOSE).tap()
        expect(page.locator(TOGGLE)).to_be_focused()
        assert page.url == before
    finally:
        page.context.close()


@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_phone_rotation_preserves_draft_until_apply_or_cancel(
    motion_browser: Browser, mobile_site: Path, site_server: str, section: str,
) -> None:
    page = _phone(motion_browser, 393, 852, 100)
    try:
        if section == "archive":
            panel = _open_long(page, mobile_site, site_server)
            term = "样本03"
        else:
            page.goto(f"{site_server}/{section}/index.html")
            expect(page.locator("html")).to_have_attribute(
                "data-browse-hydrated", "true"
            )
            page.locator(TOGGLE).tap()
            panel = page.locator(PANEL)
            term = "续播"
        before = page.url
        target = panel.get_by_label(term)
        target.tap()
        page.set_viewport_size({"width": 852, "height": 393})
        expect(panel).to_have_attribute("aria-modal", "true")
        expect(target).to_be_checked()
        expect(panel.locator(CLOSE)).to_have_text("取消")
        assert page.url == before
        panel.locator(CLOSE).tap()
        expect(page.locator(TOGGLE)).to_be_focused()
        page.locator(TOGGLE).tap()
        expect(target).not_to_be_checked()
        search = panel.locator("[data-filter-option-search]")
        top = search.evaluate("el => el.getBoundingClientRect().top")
        search.fill(term)
        assert abs(search.evaluate("el => el.getBoundingClientRect().top") - top) <= 1
        target.tap()
        page.set_viewport_size({"width": 393, "height": 852})
        expect(panel).to_have_attribute("aria-modal", "true")
        expect(target).to_be_checked()
        expect(search).to_have_value(term)
        assert page.url == before
        panel.locator(APPLY).tap()
        expect(panel).to_be_hidden()
        expect(page.locator(".subject-row:visible")).to_have_count(1)
        if section == "archive":
            assert parse_qs(urlsplit(page.url).query)["tag"] == [term]
            page.go_back()
            expect(page).to_have_url(before)
        else:
            # Quarter filters are session state and do not write navigation entries.
            assert page.url == before
            page.locator(TOGGLE).tap()
            expect(target).to_be_checked()
    finally:
        page.context.close()
