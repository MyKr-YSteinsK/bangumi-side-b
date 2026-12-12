"""Reading space and recoverable Archive detail requests on generated pages."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import motion_page as motion_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.mark.parametrize("section", ("2026-07", "archive"))
@pytest.mark.parametrize("width", (360, 393, 430, 768, 1440))
def test_long_detail_keeps_space_for_reading(
    section: str, width: int, motion_page: Page, mobile_site: Path, site_server: str,
) -> None:
    page = motion_page
    page.set_viewport_size({"width": width, "height": 852})
    page.emulate_media(reduced_motion="reduce")
    payload = json.loads(
        (mobile_site / "data/quarters/2026-07.json").read_text(encoding="utf-8")
    )
    record = payload["tv"]["continuing"][0]
    title = "七月的海岸线与末班列车 <abc> " + "OverTheHorizon" * 4
    record.update(
        preferred_title=title,
        original_title="AParallelWorld" * 6,
        display_summary="海风吹过站台。\n列车开往七月。" * 50,
        aliases=["<img>", "X" * 120],
        allowed_tags=["幻想", "长标签" * 22],
    )
    page.route("**/data/quarters/2026-07.json*", lambda r: r.fulfill(json=payload))
    query = "?year=2026&occ=2026-07.continuing" if section == "archive" else ""
    page.goto(f"{site_server}/{section}/index.html{query}#bgm-101")
    panel = page.locator("[data-detail-panel]")
    heading = panel.locator(".detail-hero h2")
    expect(heading).to_have_text(title)
    expect(panel).to_contain_text("<img>")
    expect(panel.locator(".detail-summary p")).to_be_visible()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        expect(page.locator("html")).to_have_attribute("data-theme", scheme)
        metrics = panel.evaluate("""node => {
          const summary = node.querySelector('.detail-summary p');
          const title = node.querySelector('h2');
          return {
            overflow: node.scrollWidth - node.clientWidth,
            titleFits: title.scrollWidth <= title.clientWidth + 1
              && title.scrollHeight <= title.clientHeight + 1,
            size: parseFloat(getComputedStyle(summary).fontSize),
            head: node.querySelector('.detail-head').getBoundingClientRect().height,
          };
        }""")
        assert metrics["size"] >= 16, metrics
        assert metrics["overflow"] <= 1 and metrics["titleFits"], metrics
        if width < 768:
            assert metrics["head"] <= 72, metrics
    top = page.evaluate("scrollY")
    panel.evaluate("node => { node.scrollTop = node.scrollHeight; }")
    assert panel.evaluate(
        """node => node.querySelector('.detail-hero').getBoundingClientRect().bottom
          <= node.getBoundingClientRect().top"""
    )
    close = panel.locator("[data-detail-close]")
    expect(close).to_be_in_viewport(ratio=1)
    if width < 768:
        box = close.bounding_box()
        assert box and min(box["height"], box["width"]) >= 44
        assert page.evaluate("scrollY") == top


@pytest.mark.parametrize("exit_first", (False, True))
def test_archive_retry_is_bound_to_current_selection(
    exit_first: bool, motion_page: Page, site_server: str,
) -> None:
    page = motion_page
    requests: list[Route] = []

    def hold_retry(route: Route) -> None:
        requests.append(route)
        if len(requests) == 1:
            route.fulfill(status=503, body="Service unavailable")
        elif len(requests) > 2:
            route.abort()

    page.route("**/data/quarters/2026-04.json*", hold_retry)
    page.goto(f"{site_server}/archive/index.html?year=2026&q=101")
    trigger = page.locator(
        '[data-subject-id="101"][data-quarter="2026-04"] [data-open-subject]'
    )
    list_url = page.url
    trigger.press("Enter")
    panel = page.locator("[data-detail-panel]")
    close = panel.locator("[data-detail-close]")
    expect(panel.get_by_role("heading")).to_contain_text("详情")
    detail_url = page.url
    history = page.evaluate("window.history.length")
    close.evaluate("el => { window.returnControl = el; }")
    retry = panel.get_by_role("button", name="重新加载", exact=True)
    expect(retry).to_be_visible(timeout=1500)
    with page.expect_request("**/data/quarters/2026-04.json*"):
        retry.press("Enter")
    expect(close).to_be_focused()
    expect(panel).to_contain_text("正在读取季度详情")
    expect(panel).to_contain_text("中文 101")
    expect(retry).to_have_count(0)
    assert page.url == detail_url
    assert page.evaluate("window.history.length") == history
    assert len(requests) == 2
    if exit_first:
        close.press("Enter")
        expect(page).to_have_url(list_url)
        expect(trigger).to_be_focused()
    with page.expect_response("**/data/quarters/2026-04.json*") as response:
        requests[1].continue_()
    response.value.finished()
    if exit_first:
        trigger.press("Enter")
        expect(panel.get_by_role("heading")).to_contain_text("详情")
        assert len(requests) == 3
    else:
        expect(panel.locator(".detail-hero h2")).to_have_text("中文 101")
        expect(close).to_be_focused()
        assert close.evaluate("el => el === window.returnControl")
        assert page.url == detail_url
        assert page.evaluate("window.history.length") == history
        assert len(requests) == 2
    close.press("Enter")
    expect(page).to_have_url(list_url)
    expect(trigger).to_be_focused()
