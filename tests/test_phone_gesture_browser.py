"""Phone detail gestures, interruptions and touch-generated clicks."""

from __future__ import annotations

import time
from collections.abc import Iterator
from itertools import pairwise

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.test_mobile_webkit_browser import mobile_site as mobile_site
from tests.test_mobile_webkit_browser import motion_browser as motion_browser
from tests.test_mobile_webkit_browser import phone_page
from tests.test_mobile_webkit_browser import site_server as site_server

pytestmark = [pytest.mark.browser, pytest.mark.deep_regression]


@pytest.fixture
def phone(motion_browser: Browser) -> Iterator[Page]:
    page = phone_page(motion_browser, 393, 852, 100)
    try:
        yield page
    finally:
        page.context.close()


def _open(
    page: Page, site: str, section: str = "2026-07", *, standalone: bool = True,
) -> None:
    if standalone:
        page.add_init_script(
            "Object.defineProperty(navigator, 'standalone', {value: true})"
        )
    page.goto(
        f"{site}/{section}/index.html", wait_until="domcontentloaded", timeout=20000
    )
    expect(page.locator("html")).to_have_attribute("data-browse-hydrated", "true")
    page.evaluate("""document.styleSheets[0].insertRule(
        '.detail-hero {animation-play-state: paused !important}'
    )""")
    card = page.locator(".subject-row:visible [data-open-subject]").nth(8)
    card.evaluate("""node => {
      node.scrollIntoView({block: "center", behavior: "instant"});
      window.card = node;
      node.addEventListener("pointerdown", () => {
        window.savedY = scrollY;
        window.savedTop = node.getBoundingClientRect().top;
      }, {once: true});
      window.initialUrl = location.href;
      window.pops = 0;
      addEventListener("popstate", () => window.pops++);
    }""")
    # Archive rows enter from 8px below their final position.
    page.wait_for_function("""!card.closest('article').getAnimations({subtree:true})
        .some(a => a.playState === 'running')""")
    card.tap()
    expect(page.locator(".detail-hero")).to_be_visible()
    page.evaluate("""() => {
      const panel = document.querySelector("[data-detail-panel]");
      window.layer = document.querySelector("[data-workspace]");
      window.x = () => layer.getBoundingClientRect().left;
      window.fire = (type, dx=0, dy=0, id=5, target=panel, from=0) => {
        const edge = innerWidth === 852 ? 66 : 8;
        target.dispatchEvent(new PointerEvent(type, {
          bubbles: true, cancelable: true, pointerType: 'touch',
          pointerId: id, isPrimary: id === 5, buttons: type === 'pointerup' ? 0 : 1,
          clientX: from + edge + dx, clientY: 200 + dy,
        }));
      };
      window.drag = dx => {fire('pointerdown'); fire('pointermove', dx)};
      window.panel = panel;
    }""")


def _expect_return(page: Page) -> None:
    page.wait_for_function(
        "panel.hidden && location.href === initialUrl && pops === 1"
    )
    assert page.evaluate("""() => [
      document.activeElement === card, Math.abs(scrollY - savedY) <= 1,
      Math.abs(card.getBoundingClientRect().top - savedTop) <= 1,
      !document.documentElement.style.overflow, !layer.style.transform,
      layer.getAnimations().length === 0, !card.closest('[inert]'),
    ]""") == [True] * 7, page.evaluate(
        "[savedY, scrollY, savedTop, card.getBoundingClientRect().top]"
    )


@pytest.mark.parametrize("section", ["archive", "2026-07"])
@pytest.mark.parametrize("viewport", [(393, 852), (852, 393), (852, 325)])
def test_touch_entry_short_drag_and_commit(
    phone: Page, site_server: str, section: str, viewport: tuple[int, int],
) -> None:
    width, height = viewport
    phone.set_viewport_size({"width": width, "height": height})
    phone.emulate_media(
        reduced_motion="no-preference",
        color_scheme="dark" if width == 852 else "light",
    )
    _open(phone, site_server, section)
    points = phone.evaluate("""() => {
      const hero = panel.querySelector(".detail-hero");
      const back = panel.querySelector("[data-detail-close]");
      const a = hero.getAnimations().find(a => a.animationName === "detail-in");
      const samples = [0, .25, .5, 1].map(t => {
        a.currentTime = t * a.effect.getTiming().duration;
        return [hero, back].map(n => n.getBoundingClientRect().left);
      });
      a.finish();
      return samples;
    }""")
    assert len({point[1] for point in points}) == 1
    assert all(a[0] > b[0] for a, b in pairwise(points))

    for dx in (3, 7, 8):
        assert phone.evaluate("""dx => {
          drag(dx);
          const result = [x(), panel.dataset.detailGesture];
          fire('pointerup', dx);
          return result;
        }""", dx) == [0, "possible-drag"]

    # The last pixel before the original threshold must still cancel.
    limit = 118 if width == 393 else 256
    offsets = phone.evaluate("""dx => {
      drag(dx);
      const start = x();
      fire("pointerup", dx);
      const a = layer.getAnimations()[0];
      a.pause();
      const samples = [0, .1, .25, .5, .75, 1].map(t => {
        a.currentTime = t * a.effect.getTiming().duration;
        return x();
      });
      a.finish();
      return [start, ...samples];
    }""", limit - 1)
    assert offsets[0] == offsets[1] == limit - 1 - 8
    assert all(a > b for a, b in pairwise(offsets[1:]))
    assert offsets[-1] == 0
    assert phone.evaluate("!panel.hidden && pops === 0")
    phone.evaluate("dx => {drag(dx); fire('pointerup', dx)}", limit)
    _expect_return(phone)


def test_interrupt_drag_and_regrab_without_jumping(
    phone: Page, site_server: str,
) -> None:
    phone.emulate_media(reduced_motion="no-preference")
    _open(phone, site_server)
    assert phone.evaluate("""() => {
      drag(80);
      fire("pointercancel", 80, 0, 9);
      fire("lostpointercapture", 80, 0, 5, panel.querySelector("h2"));
      return [x(), panel.dataset.detailGesture];
    }""") == [72, "dragging"]
    samples = phone.evaluate("""() => {
      fire("lostpointercapture", 80);
      const a = layer.getAnimations()[0];
      a.pause();
      a.currentTime = 32;
      const from = x();
      fire("pointerdown", from);
      const start = x();
      fire("pointermove", from + 19);
      const next = x();
      fire("pointercancel", from + 19);
      return [from, start, next];
    }""")
    assert 0 < samples[0] < 72
    assert samples[1] == pytest.approx(samples[0], abs=.1)
    assert samples[2] == pytest.approx(samples[0] + 11, abs=.1)
    phone.wait_for_function("!x() && !layer.getAnimations().length")
    for event in ("blur", "resize", "pagehide"):
        assert phone.evaluate("""event => {
          drag(80);
          dispatchEvent(new Event(event));
          fire("pointerup", 160);
          return [panel.dataset.detailGesture, x(), layer.style.transform];
        }""", event) == ["cancel", 0, ""]

    phone.evaluate("""() => {
      drag(70);
      fire("pointerup", 70);
      layer.getAnimations()[0].pause();
    }""")
    phone.emulate_media(reduced_motion="reduce")
    phone.wait_for_function("!x() && !layer.getAnimations().length")
    assert phone.evaluate("!panel.hidden && pops === 0 && scrollY === savedY"), (
        phone.evaluate("[savedY, scrollY, pops]")
    )
    phone.locator("[data-detail-close]").press("Enter")
    _expect_return(phone)


@pytest.mark.parametrize("standalone", [True, False])
def test_native_scroll_tap_and_motion_fallback(
    phone: Page, site_server: str, standalone: bool,
) -> None:
    _open(phone, site_server, standalone=standalone)
    assert phone.evaluate("!panel.getAnimations({subtree:true}).length")
    assert phone.evaluate("""() => {
      fire('pointerdown', 38);
      fire('pointermove', 200);
      fire('pointerup', 200);
      fire('pointerdown');
      fire('pointermove', 3, 40);
      fire('pointerup', 150, 42);
      drag(58);
      const distance = x();
      fire('pointerup', 58);
      return [distance, x(), layer.getAnimations().length, pops];
    }""") == [50 if standalone else 0, 0, 0, 0]
    phone.emulate_media(reduced_motion="no-preference")
    assert phone.evaluate("""() => {
      layer.animate = undefined;
      drag(58);
      fire("pointerup", 58);
      return [x(), layer.style.transform, panel.hidden];
    }""") == [0, "", False]
    phone.locator("[data-detail-close]").tap(position={"x": 9, "y": 22})
    _expect_return(phone)


@pytest.mark.parametrize("motion_browser", ["chromium"], indirect=True)
def test_chromium_back_button_tap_tolerance_and_followup(
    phone: Page, site_server: str,
) -> None:
    # DOM PointerEvents alone cannot exercise synthesized clicks or capture.
    _open(phone, site_server)
    cdp = phone.context.new_cdp_session(phone)
    back = phone.locator("[data-detail-close]")
    box = back.bounding_box()
    assert box is not None
    x = round(box["x"]) + 9
    y = round(box["y"]) + 22
    # A consistent input clock keeps the browser's velocity estimate
    # independent of local CPU load and Playwright transport latency.
    stamp = time.time() - 1.5
    for dx in (10, 15, 52, 7):
        # Send a continuous drag. A single 49px jump can consume the next
        # native tap in Chromium even on a page without gesture handling.
        moves = (3, 12, 23, 32, 41, 48, 52) if dx == 52 else (3, dx)
        for offset in (0, *moves):
            stamp += .042
            cdp.send("Input.dispatchTouchEvent", {
                "timestamp": stamp,
                "type": "touchMove" if offset else "touchStart",
                "touchPoints": [{"id": 1, "x": x + offset, "y": y}],
            })
        # The last pointermove may be coalesced into the next frame.
        phone.wait_for_function("dx => x() === Math.max(0, dx - 8)", arg=dx)
        stamp += .042
        cdp.send("Input.dispatchTouchEvent", {
            "timestamp": stamp, "type": "touchEnd", "touchPoints": []
        })
        if dx > 8:
            expect(back).to_be_visible()
            assert phone.evaluate("!pops && !x()")
    _expect_return(phone)


@pytest.mark.parametrize("motion_browser", ["chromium"], indirect=True)
def test_pinching_the_page_leaves_panning_to_the_browser(
    phone: Page, site_server: str,
) -> None:
    _open(phone, site_server)
    cdp = phone.context.new_cdp_session(phone)
    for distance in range(25, 121, 7):
        cdp.send("Input.dispatchTouchEvent", {
            "type": "touchStart" if distance == 25 else "touchMove",
            "touchPoints": [
                {"id": 1, "x": 188, "y": 340 - distance},
                {"id": 2, "x": 188, "y": 340 + distance},
            ],
        })
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    phone.wait_for_function("""visualViewport.scale > 1
        && !panel.hasAttribute('data-edge-navigation')""")
    assert phone.evaluate("""() => {
      drag(180);
      fire("pointerup", 180);
      return [x(), panel.hidden, pops];
    }""") == [0, False, 0]
    cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1})
    phone.wait_for_function("""visualViewport.scale === 1
        && panel.hasAttribute('data-edge-navigation')""")
    phone.evaluate("drag(180); fire('pointerup', 180)")
    _expect_return(phone)
