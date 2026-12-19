"""Touch geometry, readable facts and local color on the real detail surface."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Browser, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.mark.parametrize(
    ("width", "height", "scale"),
    [(393, 852, 100), (393, 675, 100), (852, 393, 100), (852, 325, 100),
     (393, 852, 150), (393, 852, 200), (320, 650, 200)],
)
def test_phone_detail_reading_order_and_insets(
    motion_browser: Browser, mobile_site: Path, site_server: str,
    width: int, height: int, scale: int,
) -> None:
    page = phone_page(motion_browser, width, height, scale)
    try:
        payload = json.loads((mobile_site / "data/quarters/2026-07.json").read_bytes())
        record = payload["tv"]["continuing"][0]
        record.update(
            preferred_title="小城与春日海岸线的最后一封信",
            original_title="小さな町と春の海岸線に届く最後の手紙",
            display_summary="海风吹过站台。列车开往七月。\n" * 50,
            source="来源未知",
            allowed_tags=["校园", "夜空 <A>"],
            aliases=["沿海电车", "<img>"],
        )
        page.route("**/data/quarters/2026-07.json*", lambda r: r.fulfill(json=payload))
        page.route("**/covers/101.webp*", lambda r: r.abort())
        page.goto(
            f"{site_server}/2026-07/index.html#bgm-101",
            wait_until="domcontentloaded", timeout=20000,
        )
        panel = page.locator("[data-detail-panel]")
        close = panel.get_by_role("button", name="返回结果")
        retry = panel.get_by_role("button", name="重新加载封面")
        expect(retry).to_be_visible()
        assert not panel.evaluate('p => p.style.getPropertyValue("--poster-tint")')
        expect(panel.locator(".detail-topbar__context time")).to_have_text("2026 夏季")
        expect(panel.locator(".detail-facts")).to_contain_text("2026 春季")
        source = panel.locator(".detail-facts div").filter(has_text="来源")
        expect(source.locator("dd")).to_have_text("未知")
        expect(panel.locator(".detail-tags li")).to_have_text(record["allowed_tags"])
        expect(panel.locator(".detail-aliases li")).to_have_text(record["aliases"])
        expect(panel.locator(".detail-aliases img")).to_have_count(0)
        insets = {393: (0, 59, 34), 852: (59, 0, 21)}
        left, top, bottom = insets.get(width, (16, 16, 16))
        metrics = panel.evaluate("""p => {
          const box = sel => p.querySelector(sel).getBoundingClientRect();
          const intro = p.querySelector(".detail-summary p");
          const nodes = Array.from(p.querySelectorAll(
            "h2,.detail-original,.detail-rating,.detail-score,dt,dd,time,button,li"
          ));
          return {
            overflow: p.scrollWidth - p.clientWidth,
            clipped: nodes.some(n => n.scrollWidth > n.clientWidth + 1
              || n.scrollHeight > n.clientHeight + 1),
            close: box(".detail-close"), title: box("h2"),
            when: box("time"), facts: box(".detail-facts"),
            rating: box(".detail-rating"),
            poster: box(".detail-cover-button"), retry: box(".detail-cover-retry"),
            intro: box(".detail-summary p"),
            line: parseFloat(getComputedStyle(intro).lineHeight),
          };
        }""")
        assert metrics["overflow"] <= 1 and not metrics["clipped"], metrics
        back = metrics["close"]
        assert back["x"] >= left and back["y"] >= top
        assert min(back["height"], back["width"]) >= 44
        assert metrics["when"]["right"] <= width - left
        assert metrics["poster"]["left"] >= left
        assert metrics["retry"]["bottom"] <= metrics["poster"]["bottom"] + 1
        assert metrics["rating"]["left"] > metrics["poster"]["right"]
        if scale == 100:
            assert metrics["facts"]["bottom"] < height - bottom
            assert metrics["intro"]["top"] + 2 * metrics["line"] <= height - bottom + 1
            if width == 852:
                assert metrics["title"]["left"] > metrics["poster"]["right"]
            else:
                assert metrics["title"]["bottom"] < metrics["poster"]["top"]
        else:
            assert metrics["facts"]["top"] >= metrics["poster"]["bottom"]
        panel.evaluate("p => { p.scrollTop = p.scrollHeight; }")
        expect(close).to_be_in_viewport(ratio=1)
        assert close.bounding_box()["y"] == pytest.approx(back["y"], abs=1)
        link = panel.locator(".detail-footer a")
        expect(link).to_have_attribute("href", "https://bgm.tv/subject/101")
        box = link.bounding_box()
        assert box["height"] >= 44 and box["y"] + box["height"] <= height - bottom + 1
        close.tap()
        expect(panel).to_be_hidden()
    finally:
        page.context.close()


@pytest.mark.parametrize("mode", ["legacy", "invalid", "colored"])
def test_current_original_alone_can_color_detail(
    motion_browser: Browser, site_server: str, mobile_site: Path, mode: str,
) -> None:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        payload = json.loads((mobile_site / "data/quarters/2026-07.json").read_bytes())
        record = payload["tv"]["continuing"][0]
        assert record["cover_tint"] == "#8a3147"
        if mode == "legacy":
            del record["cover_tint"]
        if mode == "invalid":
            record["cover_tint"] = "url(https://example.invalid/tint)"
        page.route("**/data/quarters/2026-07.json*", lambda r: r.fulfill(json=payload))
        page.add_init_script("""
          window.reads = 0;
          CanvasRenderingContext2D.prototype.getImageData = () => {
            window.reads++;
            throw new Error("Canvas unavailable");
          };
        """)
        requests: list[str] = []
        page.on("request", lambda req: requests.append(req.url))
        page.goto(
            f"{site_server}/2026-07/index.html?q=101",
            wait_until="domcontentloaded", timeout=20000,
        )
        expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
        page.locator('[data-subject-id="101"] [data-open-subject]').tap()
        panel = page.locator("[data-detail-panel]")
        preview = panel.get_by_role("button", name="查看封面")
        expect(preview).to_be_enabled()
        prop = 'node => node.style.getPropertyValue("--poster-tint")'
        tint = "#8a3147" if mode == "colored" else ""
        assert panel.evaluate(prop) == tint
        page.context.set_offline(True)
        preview.tap()
        expect(page.locator("dialog.cover-lightbox")).to_be_visible()
        page.keyboard.press("Escape")
        expect(preview).to_be_focused()
        assert page.evaluate("window.reads") == 0
        assert sum("/covers/101.webp" in url for url in requests) == 1
        assert all(url.startswith(site_server) for url in requests)
        panel.get_by_role("button", name="返回结果").tap()
        page.locator("[data-search]").fill("303")
        page.locator('[data-subject-id="303"] [data-open-subject]').tap()
        expect(panel.locator(".detail-cover--missing")).to_be_visible()
        assert panel.evaluate(prop) == ""
        assert page.evaluate("window.reads") == 0
    finally:
        page.context.close()
