"""Applied and pending edits across Quarter and Archive."""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

from tests.test_site_builder import _build_fixture
from tests.test_unified_site_browser import _archive_catalog_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    builder, _ = _build_fixture(
        tmp_path_factory.mktemp("edit-site"),
        include_same_quarter_tv=True,
        extra_same_quarter_tv=1,
    )
    builder.build()
    with _archive_catalog_server(builder.site_directory, {}) as server:
        yield server


@pytest.fixture(scope="module", params=("chromium", "webkit"))
def browser(request: pytest.FixtureRequest) -> Iterator[Browser]:
    with (
        sync_playwright() as runner,
        getattr(runner, request.param).launch() as browser,
    ):
        yield browser


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    with browser.new_context(
        service_workers="block", reduced_motion="reduce"
    ) as context:
        yield context.new_page()


@pytest.fixture
def touch_page(browser: Browser) -> Iterator[Page]:
    with browser.new_context(
        service_workers="block",
        viewport={"width": 393, "height": 852},
        is_mobile=True,
        has_touch=True,
    ) as context:
        yield context.new_page()


def _open(page: Page, site: str, kind: str) -> None:
    page.set_default_timeout(8000)
    path = "2026-07/index.html" if kind == "quarter" else "archive/index.html?year=2026"
    page.goto(f"{site}/{path}")
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")


@pytest.mark.parametrize("kind", ["quarter", "archive"])
@pytest.mark.parametrize("clear_all", [False, True], ids=["query", "all"])
def test_mobile_edit_query_needs_apply(
    touch_page: Page, site: str, kind: str, clear_all: bool
) -> None:
    page = touch_page
    _open(page, site, kind)
    search = page.locator("[data-search]")
    search.fill("中文 303")
    toggle = page.locator("[data-filter-toggle]")
    panel = page.locator("[data-filter-panel]")
    premiere = panel.locator('[data-filter-value="premiere"]')
    apply = panel.locator(".filter-apply-mobile")
    rows = page.locator(".subject-row:visible")
    toggle.tap()
    premiere.check()
    apply.tap()
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-subject-id", "303")
    applied_url = page.url
    history_length = page.evaluate("history.length")
    expected = (2 if kind == "quarter" else 3) + int(clear_all)

    for commit in (False, True):
        toggle.tap()
        expect(premiere).to_be_checked()
        chips = panel.locator("[data-filter-workspace-active]")
        expect(chips).to_contain_text("中文 303")
        if clear_all:
            panel.locator("[data-filter-workspace-clear]").tap()
            expect(chips).to_be_hidden()
        else:
            chips.get_by_role("button", name="中文 303").tap()
            expect(premiere).to_be_checked()
        expect(search).to_have_value("中文 303")
        expect(apply).to_have_text(f"显示 {expected} 部")
        assert page.url == applied_url
        assert page.evaluate("history.length") == history_length
        if commit:
            apply.tap()
        else:
            panel.get_by_role("button", name="关闭筛选").tap()
            expect(search).to_have_value("中文 303")
            expect(rows).to_have_count(1)
            expect(rows).to_have_attribute("data-subject-id", "303")
            assert page.url == applied_url

    expect(search).to_have_value("")
    expect(rows).to_have_count(expected)
    if kind == "archive":
        params = parse_qs(urlsplit(page.url).query)
        assert "q" not in params
        assert params.get("section") == (None if clear_all else ["premiere"])
        assert page.evaluate("history.length") == history_length + 1
        page.go_back()
        expect(page).to_have_url(applied_url)
        expect(search).to_have_value("中文 303")
        expect(rows).to_have_count(1)
        expect(rows).to_have_attribute("data-subject-id", "303")


@pytest.mark.parametrize("kind", ["quarter", "archive"])
def test_desktop_edit_query_updates_results_immediately(
    page: Page, site: str, kind: str
) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    _open(page, site, kind)
    search = page.locator("[data-search]")
    search.fill("303")
    page.locator("[data-filter-toggle]").click()
    panel = page.locator("[data-filter-panel]")
    panel.locator('[data-filter-value="premiere"]').check()
    panel.locator("[data-filter-workspace-active] button", has_text="303").click()
    expect(search).to_have_value("")
    expect(page.locator(".subject-row:visible")).to_have_count(
        2 if kind == "quarter" else 3
    )
    if kind == "archive":
        assert parse_qs(urlsplit(page.url).query) == {
            "year": ["2026"],
            "section": ["premiere"],
        }


def test_archive_scope_tabs_move_focus_before_confirming(page: Page, site: str) -> None:
    _open(page, site, "archive")
    tabs = page.locator("[data-scope-choice]")
    year = page.locator('[data-scope-choice="year"]')
    year.focus()
    year_url = page.url
    for key, target in (
        ("ArrowRight", "range"),
        ("End", "local"),
        ("ArrowRight", "quarter"),
        ("ArrowLeft", "local"),
        ("Home", "quarter"),
    ):
        page.keyboard.press(key)
        focused = page.locator(f'[data-scope-choice="{target}"]')
        expect(focused).to_be_focused()
        expect(focused).to_have_attribute("tabindex", "0")
        assert tabs.evaluate_all("els => els.filter(e => e.tabIndex === 0).length") == 1
        expect(year).to_have_attribute("aria-selected", "true")
        assert page.url == year_url
    assert tabs.evaluate_all("""tabs => tabs.every(tab => {
      const panel = document.getElementById(tab.getAttribute('aria-controls'));
      return tab.id && panel?.getAttribute('role') === 'tabpanel'
        && panel.getAttribute('aria-labelledby') === tab.id;
    })""")
    page.keyboard.press("Tab")
    expect(year).to_have_attribute("tabindex", "0")
    year.press("Home")
    page.keyboard.press("Enter")
    expect(page.locator("[data-archive-quarter-selector]")).to_be_visible()
    page.keyboard.press("End")
    page.keyboard.press("Space")
    expect(page.locator("[data-archive-local-selector]")).to_be_visible()
    assert parse_qs(urlsplit(page.url).query)["local"] == ["1"]
    page.go_back()
    expect(page).to_have_url(year_url)
    expect(year).to_have_attribute("aria-selected", "true")
    expect(year).to_have_attribute("tabindex", "0")
