"""Check both browse toolbars on one generated site, including short viewports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, Route, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]

VIEWPORTS = (
    (360, 800), (393, 852), (430, 932), (768, 1024),
    (852, 393), (1024, 768), (1440, 900),
)


def _assert_toolbar(page: Page, width: int) -> None:
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    for selector in (
        "[data-search]", "[data-filter-toggle]", "[data-sort-toggle]",
        "button[data-view-mode=grid]", "button[data-view-mode=list]",
    ):
        assert page.locator(selector).is_visible()

    # A control can overflow the master pane without increasing document width.
    # Check the actual hit target, scrolling only if a short viewport requires it.
    controls = page.locator(
        ":is([data-mobile-menu-toggle], .quarter-nav a, .quarter-nav button, "
        ".scope-tabs button, .archive-selector .select-trigger, "
        ".browser-controls button, .browser-controls input, "
        ".archive-browser__toolbar button):visible"
    ).evaluate_all("""nodes => nodes.map(node => {
      let rect = node.getBoundingClientRect();
      if (rect.bottom > innerHeight || rect.top < 0) {
        node.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
        rect = node.getBoundingClientRect();
      }
      const hit = document.elementFromPoint(
        rect.left + rect.width / 2, rect.top + rect.height / 2
      );
      const bar = node.closest('.browser-controls')?.getBoundingClientRect();
      const panel = document.querySelector('.workspace').getBoundingClientRect();
      return {
        label: node.innerText || node.getAttribute('aria-label') || 'search',
        x: rect.x, y: rect.y, width: rect.width, height: rect.height,
        hit: node.contains(hit),
        contained: !bar || (rect.left >= bar.left - 1 && rect.right <= bar.right + 1),
        overlaps: panel.width > 0 && rect.right > panel.left && rect.left < panel.right
          && rect.bottom > panel.top && rect.top < panel.bottom,
      };
    })""")
    assert controls
    for control in controls:
        assert 0 <= control["x"] <= width - control["width"] + 1, control
        assert control["contained"] and not control["overlaps"], control
        assert control["hit"], control
        if width < 768:
            assert min(control["width"], control["height"]) >= 44, control
    content, available = page.locator(".browser-controls").evaluate(
        "bar => [bar.scrollWidth, bar.clientWidth]"
    )
    assert content <= available + 1


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_first_paint_and_scope_navigation(
    motion_browser: Browser, site_server: str, section: str, scheme: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    page.emulate_media(color_scheme=scheme)
    quarter = section != "archive"
    held: list[Route] = []
    data = "quarters/2026-07.json" if quarter else "archive-index.json"
    page.route(f"**/data/{data}*", lambda route: held.append(route))
    try:
        with page.expect_request(f"**/data/{data}*"):
            page.goto(
                f"{site_server}/{section}/index.html", wait_until="domcontentloaded"
            )
        if quarter:
            expect(page.locator("[data-results-summary]")).to_contain_text("正在读取")
        else:
            expect(page.locator("[data-archive-pending]")).to_be_visible()
        assert len(held) == 1
        layout = """() => {
          const box = sel => document.querySelector(sel)?.getBoundingClientRect();
          return [
            box('h1').y, box('[data-search]').x, box('[data-search]').y,
            box('[data-filter-toggle]').y, box('[data-results-summary]').y,
            box('.subject-row:not([hidden])')?.y
          ];
        }"""
        before = page.evaluate(layout)
        held.pop().continue_()
        page.wait_for_function(
            "document.documentElement.dataset.browseHydrated === 'true'"
        )
        first = page.locator(".subject-row:visible").first
        expect(first).to_be_visible()
        after = page.evaluate(layout)
        assert after[:-1] == pytest.approx(before[:-1], abs=1)
        assert 59 < after[-1] <= (318 if quarter else 374)
        if quarter:
            assert after[-1] == pytest.approx(before[-1], abs=1)
        _assert_toolbar(page, 393)
        assert page.evaluate("""() => {
          const field = document.querySelector("[data-search]");
          const mode = document.querySelector(".mode-switch").getBoundingClientRect();
          const input = field.getBoundingClientRect();
          return parseFloat(getComputedStyle(field).fontSize) >= 16
            && Math.abs(mode.top - input.top) <= 1 && mode.right < input.left
            && document.querySelector(".brand").getBoundingClientRect().top >= 59;
        }""")
        if quarter:
            title = page.get_by_role("heading", level=1, name="2026 夏季", exact=True)
            selector = title.get_by_role("button", name="2026 夏季，选择季度 2026-07")
            selector.tap()
            expect(page.get_by_role("dialog", name="选择季度")).to_be_visible()
            page.keyboard.press("Escape")
            expect(selector).to_be_focused()
            prev = page.get_by_role("link", name="上一季 2026-04")
            expect(prev).to_have_attribute("href", "../2026-04/index.html")
        else:
            label = page.locator("[data-archive-scope-label]")
            expect(label).to_have_text("YEAR / 2026")
            page.get_by_role("tab", name="仅本机").tap()
            expect(label).to_have_text("LOCAL / 仅本机可用")
            assert label.evaluate("el => el.clientWidth > 1")
            page.get_by_role("tab", name="年度").tap()
            expect(label).to_have_text("YEAR / 2026")
    finally:
        page.context.close()


@pytest.mark.parametrize("width,height", VIEWPORTS)
@pytest.mark.parametrize("mode", ["grid", "list"])
@pytest.mark.parametrize("section", ["2026-07", "archive"])
def test_browse_toolbar_and_readability(
    motion_page: Page,
    site_server: str,
    section: str,
    mode: str,
    width: int,
    height: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": height})
    if mode == "list":
        page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    page.goto(f"{site_server}/{section}/index.html")
    page.wait_for_function("""mode => {
      const root = document.querySelector('main[data-archive-app]');
      return document.documentElement.dataset.browseHydrated === 'true'
        && root?.dataset.viewMode === mode && !root.querySelector('.master-pane').inert
        && root.querySelector('.subject-row:not([hidden])')?.getClientRects().length;
    }""", arg=mode)
    row = page.locator(".subject-row:visible").first
    first = row.evaluate("""node => {
      const font = s => parseFloat(getComputedStyle(node.querySelector(s)).fontSize);
      return {
        top: node.getBoundingClientRect().top,
        title: font('.subject-row__title'),
        meta: font('.subject-row__meta'),
      };
    }""")
    _assert_toolbar(page, width)
    if width == 393:
        assert 0 < first["top"] <= (443 if section == "archive" else 317.5), first
    if width == 1440 and section == "archive":
        assert 0 < first["top"] <= 527, first
    assert first["title"] >= 14 and first["meta"] >= 12, first


@pytest.mark.parametrize("mode", ["grid", "list"])
def test_phone_card_reading_survives_deferred_hydration(
    motion_browser: Browser, site_server: str, mode: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    page.add_init_script(f"localStorage.setItem('bsb-browse-view-mode', '{mode}')")
    scripts: list[Route] = []
    page.route("**/assets/app.*.js", lambda route: scripts.append(route))
    try:
        with page.expect_request("**/assets/app.*.js"):
            page.goto(f"{site_server}/2026-07/index.html", wait_until="commit")
        cards = page.locator('[data-list-section="tv"] .subject-row:visible')
        first = cards.first
        first.wait_for()
        assert len(scripts) == 1
        # The server and the app should present the same poster and rating geometry.
        boxes = """row => ['cover','title','score'].flatMap(name => {
          const box = row.querySelector('.subject-row__'+name).getBoundingClientRect();
          return [box.width, box.height, box.x - row.getBoundingClientRect().x];
        })"""
        key = first.get_attribute("data-record-key")
        before = first.evaluate(boxes)
        if mode == "grid":
            assert before[0] > 100
        else:
            assert before[0] == 52
        assert before[-3] > 0
        assert not page.locator("html").get_attribute("data-browse-hydrated")
        scripts.pop().continue_()
        expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
        card = page.locator(f'[data-record-key="{key}"].subject-row')
        assert card.evaluate(boxes) == pytest.approx(before, abs=1)
        button = card.locator("button")
        name = button.get_attribute("aria-label")
        assert name == f"打开 {card.locator('.subject-row__title').text_content()}"
        assert f"{card.get_attribute('data-rating-count')} 人评分" in (
            button.get_attribute("aria-description") or ""
        )
        assert "人" in card.locator(".subject-row__score small").inner_text()
        if mode == "grid":
            assert first.evaluate("""row => {
              const next = row.nextElementSibling;
              const rect = n => n.querySelector('.subject-row__meta')
                .getBoundingClientRect();
              const t = row.querySelector('strong');
              t.textContent = '某个地方发生的故事与新学期 第二季 学园祭篇';
              return Math.abs(rect(row).bottom - rect(next).bottom) <= 1
                && t.scrollHeight <= t.clientHeight + 1
                && parseFloat(getComputedStyle(t).fontSize) >= 16;
            }""")
    finally:
        page.context.close()


def test_archive_card_zero_is_distinct_from_missing_votes(
    motion_page: Page, site_server: str, mobile_site: Path
) -> None:
    page = motion_page
    catalog = json.loads((mobile_site / "data/catalog/2026.json").read_bytes())
    for row in catalog["records"]:
        if row["id"] == 101:
            count = 0 if row["appearance"] == "continuing" else None
            row.update(score=0, rating_count=count, original_title="", cover=None)
    page.route("**/data/catalog/2026.json", lambda route: route.fulfill(json=catalog))
    page.goto(f"{site_server}/archive/index.html?year=2026")
    page.locator(".subject-row:visible").first.wait_for()
    page.locator("[data-search]").fill("101")
    for kind in ("continuing", "premiere"):
        card = page.locator(
            f'.subject-row[data-subject-id="101"][data-appearance="{kind}"]:visible'
        )
        expect(card.locator(".subject-row__score b")).to_have_text("0.0")
        expect(card.locator(".subject-row__cover--missing")).to_be_visible()
        description = card.locator("button").get_attribute("aria-description") or ""
        assert "0.0 分" in description and "原名" not in description
        count = card.locator(".subject-row__score small")
        if kind == "continuing":
            assert "0 人评分" in description and "0 人" in count.inner_text()
        else:
            assert "人评分" not in description and count.is_hidden()

@pytest.mark.parametrize("mode", ["grid", "list"])
def test_archive_card_dates_and_tall_titles(
    motion_page: Page, site_server: str, mode: str
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    if mode == "list":
        page.add_init_script("localStorage.setItem('bsb-browse-view-mode', 'list')")
    page.goto(f"{site_server}/archive/index.html?year=2026")
    page.locator(".subject-row:visible").first.wait_for()
    page.locator("[data-search]").fill("101")
    rows = page.locator(".subject-row:visible")
    page.wait_for_function("""() => [...document.querySelectorAll('.subject-row')]
        .filter(r => r.clientWidth).length === 2""")
    continuing = page.locator('[data-appearance="continuing"].subject-row:visible')
    assert sorted(rows.locator(".subject-row__season").all_inner_texts()) == [
        "2026 夏季", "2026 春季"
    ]
    description = continuing.locator("button").get_attribute("aria-description")
    assert description and "2026 夏季，续播" in description
    original = continuing.locator(".subject-row__original").text_content()
    rating = continuing.locator(".subject-row__score b").text_content()
    assert f"原名 {original}" in description
    assert f"{rating} 分" in description
    assert f"{continuing.get_attribute('data-rating-count')} 人评分" in description
    facts = continuing.locator(".subject-row__facts").inner_text()
    assert facts == "TV · 12话 · 原创动画"
    # Stress the actual result layout without changing the search or routing model.
    continuing.evaluate("""row => {
      row.querySelector('.subject-row__title').textContent = '长片名'.repeat(48);
      row.querySelector('.subject-row__original').textContent = 'Original'.repeat(50);
      row.querySelector('.subject-row__score small').firstChild.data = '123456 人';
    }""")
    for width in (360, 393, 852, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 393 if width == 852 else 852})
        page.emulate_media(color_scheme="dark" if width in (360, 852) else "light")
        date = "26-04-02" if width < 768 and mode == "grid" else "2026-04-02"
        assert rows.locator(".subject-row__when").evaluate_all(
            "(nodes, date) => nodes.every(n => n.innerText.includes(date))", date
        )
        metrics = continuing.evaluate("""row => {
          const item = name => row.querySelector('.subject-row__' + name);
          const rect = name => item(name).getBoundingClientRect();
          const text = rect('title');
          const meta = rect('meta');
          const score = rect('score');
          const line = parseFloat(getComputedStyle(item('title')).lineHeight);
          const badge = rect('appearance-badge');
          return {
            width: document.documentElement.scrollWidth,
            lines: Math.round(text.height / line),
            fit: ['meta','when','facts','season'].every(name => {
              const n = item(name);
              return n.clientWidth && n.scrollWidth <= n.clientWidth + 1
                && n.scrollHeight <= n.clientHeight + 1;
            }),
            ordered: text.bottom <= badge.top + 1 && badge.bottom <= meta.top + 1
              && rect('original').right <= badge.left + 1
              && (score.bottom <= text.top + 1 || meta.right <= score.left + 1),
          };
        }""")
        assert metrics == {
            "width": width, "lines": 4 if mode == "grid" else 3,
            "fit": True, "ordered": True,
        }
    button = continuing.locator("button")
    button.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        "location.hash === '#bgm-101' && location.search.includes('2026-07')"
    )
    assert button.get_attribute("aria-expanded") == "true"


def test_archive_unrated_continuation_keeps_season_without_cover(
    motion_page: Page, site_server: str, mobile_site: Path
) -> None:
    page = motion_page
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 360, "height": 800})
    catalog = json.loads((mobile_site / "data/catalog/2026.json").read_bytes())
    for row in catalog["records"]:
        if row["id"] == 101 and row["appearance"] == "continuing":
            row.update(
                air_date="2025-10-02", score=None, rating_count=None,
                episode_count=None, cover=None,
            )
    page.route(
        "**/data/catalog/2026.json",
        lambda route: route.fulfill(json=catalog),
    )
    page.goto(f"{site_server}/archive/index.html?year=2026")
    page.locator(".subject-row:visible").first.wait_for()
    page.locator("[data-search]").fill("101")
    card = page.locator('.subject-row[data-appearance="continuing"]:visible')
    card.wait_for()
    for mode, date in (("grid", "25-10-02"), ("list", "2025-10-02")):
        page.locator(f"button[data-view-mode={mode}]").click()
        assert card.locator(".subject-row__cover--missing").is_visible()
        assert card.locator(".subject-row__score").is_hidden()
        assert card.locator(".subject-row__facts").inner_text() == "TV · 原创动画"
        assert date in card.locator(".subject-row__when").inner_text()
        assert card.locator(".subject-row__season").inner_text() == "2026 夏季"
        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    card.locator(".subject-row__season").click()
    page.wait_for_function("location.hash === '#bgm-101'")


# Zoom via the root font, independent of the viewport scale and pixel ratio.
ENLARGED = (
    (320, 200), (360, 125), (360, 150), (360, 200), (393, 150), (393, 200), (430, 150),
    (667, 200), (768, 200), (1024, 150), (1280, 200),
)


def _set_type(page: Page, size: int) -> None:
    page.evaluate("n => document.documentElement.style.fontSize = n + '%'", size)
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => "
                  "requestAnimationFrame(() => r(true))))")


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("width,percent", ENLARGED)
def test_enlarged_browse_controls_and_cards(
    motion_page: Page, site_server: str, section: str, width: int, percent: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": 375 if width == 667 else 852})
    page.emulate_media(
        reduced_motion="reduce", color_scheme="dark" if percent == 200 else "light"
    )
    page.goto(f"{site_server}/{section}/index.html")
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    _set_type(page, percent)
    _assert_toolbar(page, width)
    page.locator("[data-search]").fill("101")
    row = page.locator('.subject-row:visible[data-appearance="continuing"]').first
    expect(row).to_be_visible()
    row.evaluate("""row => {
        row.querySelector('.subject-row__title').textContent = '长标题'.repeat(20);
        row.querySelector('.subject-row__score b').textContent = '10.0';
        row.querySelector('.subject-row__score small').firstChild.data = '123456 人';
    }""")
    for mode in ("grid", "list"):
        page.locator(f'button[data-view-mode="{mode}"]').click()
        expect(page.locator("[data-search]")).to_have_value("101")
        assert row.evaluate("""row => {
          const item = key => row.querySelector('.subject-row__' + key);
          const rect = key => item(key).getBoundingClientRect();
          const box = row.getBoundingClientRect();
          const title = rect('title'), score = rect('score'), meta = rect('meta');
          return document.documentElement.scrollWidth <= innerWidth
            && score.width > 0 && title.width > 0 && title.bottom <= meta.top + 1
            && score.left >= box.left - 1 && score.right <= box.right + 1
            && item('score').scrollWidth <= score.width + 1
            && rect('score small').width
            && item('score small').innerText.includes('123456 人')
            && (score.bottom <= title.top + 1 || score.top >= meta.bottom - 1
              || score.left >= title.right - 1)
            && item('open').scrollWidth <= box.width + 1;
        }"""), (mode, width, percent)
    page.locator("[data-search]").fill("")
    if section == "archive":
        for scope in ("range", "quarter", "year"):
            page.locator(f'[data-scope-choice="{scope}"]').click()
            expect(page.locator(f"#scope-panel-{scope}")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    else:
        page.locator("[data-quarter-selector]").click()
        sheet = page.locator("[data-quarter-sheet]")
        expect(sheet).to_be_visible()
        assert sheet.evaluate("n => n.scrollWidth <= n.clientWidth + 1")


@pytest.mark.parametrize("section", ["2026-07", "archive"])
@pytest.mark.parametrize("width,height", [(360, 852), (667, 375), (768, 1024)])
def test_sort_menu_follows_enlarged_button_and_retains_choice(
    motion_page: Page, site_server: str, section: str, width: int, height: int,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": height})
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{site_server}/{section}/index.html")
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    _set_type(page, 200)
    trigger = page.locator("[data-sort-toggle]")
    menu = page.locator("[data-sort-popover]")
    fits = """() => {
      const a = document.querySelector('[data-sort-toggle]').getBoundingClientRect();
      const m = document.querySelector('[data-sort-popover]').getBoundingClientRect();
      return m.height > 0 && m.left >= 0 && m.right <= innerWidth + 1
        && m.top >= 0 && m.bottom <= innerHeight + 1
        && (Math.abs(m.bottom - a.top + 6) <= 1 || Math.abs(m.top - a.bottom - 6) <= 1);
    }"""
    trigger.evaluate("n => n.scrollIntoView({block: 'center'})")
    _set_type(page, 200)
    trigger.press("Enter")
    expect(menu).to_be_visible()
    assert page.evaluate(fits)
    page.keyboard.press("End")
    last = menu.get_by_role("menuitemradio").last
    expect(last).to_be_focused()
    assert last.evaluate("""n => {
        const r = n.getBoundingClientRect();
        return n.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
    }""")
    label = last.inner_text()
    page.keyboard.press("Enter")
    expect(trigger).to_be_focused()
    expect(trigger).to_have_text(label)
    trigger.press("Enter")
    expect(last).to_be_focused()
    _set_type(page, 175)
    if menu.is_visible():
        assert page.evaluate(fits)
        page.keyboard.press("Escape")
    trigger.click()
    expect(menu).to_be_visible()
    assert page.evaluate(fits)
    expect(last).to_have_attribute("aria-checked", "true")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
