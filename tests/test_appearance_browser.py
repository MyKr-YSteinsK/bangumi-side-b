"""Theme selection and early rendering on the generated, versioned PWA."""

from __future__ import annotations

import functools
import http.server
import threading
from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, Route, expect

from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_site_builder import _build_fixture
from tests.test_unified_site_browser import _server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture(scope="module")
def appearance_site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("appearance")
    builder, _ = _build_fixture(root)
    public = root / "served"
    builder.site_directory = public / "bangumi-side-b"
    builder.build()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=public)
    with _server(handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/bangumi-side-b"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def appearance_page(motion_browser: Browser) -> Iterator[Page]:
    with motion_browser.new_context(
        viewport={"width": 393, "height": 852},
        color_scheme="light", service_workers="block", reduced_motion="reduce",
    ) as context:
        page = context.new_page()
        page.set_default_timeout(10000)
        yield page


def _check_palette(page: Page, theme: str, selector: str = "html") -> None:
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    # Composite computed CSS colors over their actual ancestors. Canvas resolves
    # color-mix() and translucent surfaces without depending on CSS serialization.
    sample = page.locator(selector).first
    expect(sample).to_be_visible()
    background, text = sample.evaluate("""node => {
      const ctx = document.createElement('canvas').getContext('2d');
      const paint = color => {
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
      };
      const luminance = () => {
        const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
        if (a !== 255) throw new Error('No opaque theme background');
        const linear = n => n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4;
        return .2126 * linear(r / 255) + .7152 * linear(g / 255)
          + .0722 * linear(b / 255);
      };
      const layers = [];
      for (let el = node; el; el = el.parentElement) {
        layers.push(getComputedStyle(el).backgroundColor);
      }
      layers.reverse().forEach(paint);
      const bg = luminance();
      paint(getComputedStyle(node).color);
      return [bg, luminance()];
    }""")
    assert (background < text) == (theme == "dark"), (theme, selector, background, text)
    contrast = (max(background, text) + 0.05) / (min(background, text) + 0.05)
    assert contrast >= 4.5, (theme, selector, contrast)


def _check_choice(page: Page, choice: str) -> None:
    selected = page.locator('button[data-theme-choice][aria-pressed="true"]')
    expect(selected).to_have_attribute("data-theme-choice", choice)
    unselected = page.locator('button[data-theme-choice][aria-pressed="false"]')
    expect(unselected).to_have_count(2)


def _choose(page: Page, choice: str) -> None:
    page.locator(f'button[data-theme-choice="{choice}"]').click()
    _check_choice(page, choice)


def test_system_changes_and_explicit_choices_survive_navigation(
    appearance_page: Page, appearance_site: str,
) -> None:
    page = appearance_page
    settings = f"{appearance_site}/settings/index.html"
    page.goto(f"{appearance_site}/2026-07/index.html")
    page.locator("[data-mobile-menu-toggle]").click()
    page.get_by_role("link", name="离线与设置").click()
    expect(page.locator(".theme-picker")).to_be_in_viewport(ratio=1)
    _check_choice(page, "system")
    _check_palette(page, "light")
    page.emulate_media(color_scheme="dark")
    _check_palette(page, "dark")
    _check_choice(page, "system")

    for choice, opposite in (("light", "dark"), ("dark", "light")):
        _choose(page, choice)
        assert page.evaluate("localStorage.getItem('bsb-theme')") == choice
        page.emulate_media(color_scheme=choice)
        page.emulate_media(color_scheme=opposite)
        _check_palette(page, choice)
        page.reload()
        _check_choice(page, choice)
        _check_palette(page, choice)
        for path in ("archive", "2026-07"):
            page.goto(f"{appearance_site}/{path}/index.html")
            _check_palette(page, choice, ".subject-row:visible .subject-row__title")
            _check_palette(page, choice, ".subject-row:visible .subject-row__meta")
        page.goto(settings)
        _check_choice(page, choice)

    _choose(page, "system")
    assert page.evaluate("localStorage.getItem('bsb-theme')") == "system"
    _check_palette(page, "light")
    page.emulate_media(color_scheme="dark")
    _check_palette(page, "dark")


def test_open_quarter_follows_settings_in_another_tab(
    appearance_page: Page, appearance_site: str,
) -> None:
    page = appearance_page
    page.goto(f"{appearance_site}/2026-07/index.html")
    page.locator("[data-open-subject]:visible").first.click()
    _check_palette(page, "light", ".detail-hero h2")
    detail_url = page.url
    settings = page.context.new_page()
    settings.goto(f"{appearance_site}/settings/index.html")
    settings.locator('[data-theme-choice="dark"]').press("Space")
    _check_palette(page, "dark", ".detail-hero h2")
    assert page.url == detail_url
    meta = page.locator('meta[name="theme-color"]')
    expect(meta).to_have_attribute("content", "#10121b")
    page.locator("[data-detail-close]").click()
    page.locator("[data-search]").fill("no-result-test-999999")
    _check_palette(page, "dark", "[data-no-results] strong")
    page.locator("[data-clear-all]:visible").first.click()
    page.locator("[data-mobile-menu-toggle]").click()
    _check_palette(page, "dark", "[data-mobile-menu] a")
    _choose(settings, "light")
    _check_palette(page, "light", "[data-mobile-menu] a")
    expect(meta).to_have_attribute("content", "#f8f9fc")


def test_storage_denied_keeps_system_and_in_page_choice(
    appearance_page: Page, appearance_site: str,
) -> None:
    page = appearance_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Storage blocked', 'SecurityError'); }
    })""")
    page.emulate_media(color_scheme="dark")
    page.goto(f"{appearance_site}/settings/index.html")
    _check_choice(page, "system")
    _check_palette(page, "dark")
    _choose(page, "light")
    _check_palette(page, "light")
    page.reload()
    _check_choice(page, "system")
    _check_palette(page, "dark")
    page.goto(f"{appearance_site}/archive/index.html")
    _check_palette(page, "dark", ".subject-row:visible .subject-row__title")
    assert not errors


def test_saved_theme_paints_before_the_main_script(
    appearance_page: Page, appearance_site: str,
) -> None:
    page = appearance_page
    page.add_init_script("localStorage.setItem('bsb-theme', 'dark')")
    pending: list[Route] = []
    page.route("**/assets/app.*.js", lambda route: pending.append(route))
    with page.expect_request("**/assets/app.*.js"):
        page.goto(f"{appearance_site}/2026-07/index.html", wait_until="commit")
    page.wait_for_function("""() =>
      document.querySelector('link[rel=stylesheet]')?.sheet
        && document.querySelector('.subject-row__title')""")
    assert len(pending) == 1
    assert page.locator("html").get_attribute("data-browse-hydrated") is None
    _check_palette(page, "dark", ".subject-row__title")
    pending[0].continue_()
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    _check_palette(page, "dark", ".subject-row:visible .subject-row__title")


@pytest.mark.parametrize("motion_browser", ["chromium"], indirect=True, scope="module")
def test_chromium_offline_reopen_keeps_saved_theme(
    motion_browser: Browser, appearance_site: str,
) -> None:
    with motion_browser.new_context(color_scheme="light") as context:
        page = context.new_page()
        settings = f"{appearance_site}/settings/index.html"
        page.goto(settings)
        _choose(page, "dark")
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        july = page.locator('[data-offline-quarter="2026-07"]')
        july.get_by_role("button", name="下载", exact=True).click()
        expect(july.get_by_text("已下载", exact=True)).to_be_visible(timeout=15000)
        assert page.evaluate(
            "async () => (await window.BsbPwa.getQuarterState('2026-07')).status"
        ) == "COMPLETE"
        page.close()
        context.set_offline(True)
        reopened = context.new_page()
        response = reopened.goto(f"{appearance_site}/2026-07/index.html")
        assert response and response.from_service_worker and response.ok
        assert not reopened.evaluate("navigator.onLine")
        _check_palette(reopened, "dark", ".subject-row:visible .subject-row__title")
        reopened.goto(settings)
        _check_choice(reopened, "dark")
        _check_palette(reopened, "dark")
