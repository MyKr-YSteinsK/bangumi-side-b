"""Cover tints are optional quarter display data, owned by the site transaction."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from bgm_side_b.build import cover_preview
from bgm_side_b.build.errors import BuildError
from bgm_side_b.build.fingerprint import fingerprint
from bgm_side_b.build.site_projection import CoverFact
from bgm_side_b.build.site_validation import _validate_quarter_items
from bgm_side_b.build.writer import IncrementalSiteWriter
from bgm_side_b.domain import Quarter
from tests.test_site_builder import _build_fixture, _set_preview_fixture_cover


def test_tint_rejects_noise_and_respects_transparency() -> None:
    image = Image.new("RGBA", (8, 12), (250, 30, 90, 0))
    image.putpixel((0, 0), (0, 0, 255, 255))
    assert cover_preview._sample_tint(image) == ""
    image.paste((120, 121, 125, 255), (0, 0, 8, 12))
    assert cover_preview._sample_tint(image) == ""
    image.paste((150, 10, 65, 255), (0, 0, 8, 5))
    image.paste((180, 10, 70, 255), (0, 5, 8, 9))
    image.paste((0, 0, 255, 255), (0, 9, 8, 12))
    assert cover_preview._sample_tint(image) == "#a50a43"


def test_tint_checks_cover_identity_and_remembers_neutral(tmp_path: Path) -> None:
    source = tmp_path / "neutral.webp"
    Image.new("RGB", (1, 1), "#bbbbbb").save(source, lossless=True)
    body = source.read_bytes()
    cover = CoverFact(hashlib.sha256(body).hexdigest(), len(body), source)
    tints = cover_preview.CoverTints({})
    assert tints.resolve(cover) is None
    saved = tints.snapshot([cover.content_hash])
    assert list(saved.values()) == [""]
    source.write_bytes(b"x" * len(body))
    with pytest.raises(BuildError, match="identity"):
        cover_preview.CoverTints({}).resolve(cover)
    assert cover_preview.CoverTints(saved).resolve(cover) is None


@pytest.mark.parametrize("tint", ["white", "#00ff00;", "#ABC", [], None])
def test_invalid_tint_is_rejected_and_old_records_stay_valid(tint: object) -> None:
    record = {"cover_url": "covers/101.webp"}
    payload = {"tv": {"premiere": [record]}}
    _validate_quarter_items(payload, lambda _: True, frozenset())
    record["cover_tint"] = tint
    with pytest.raises(BuildError, match="tint"):
        _validate_quarter_items(payload, lambda _: True, frozenset())


def test_tints_reuse_verified_colors_and_recover_without_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    builder, _ = _build_fixture(tmp_path)
    computed = []
    original = cover_preview._sample_tint

    def observe(image: Image.Image) -> str:
        value = original(image)
        computed.append(value)
        return value

    monkeypatch.setattr(cover_preview, "_sample_tint", observe)
    builder.build()
    data = tmp_path / "dist/site/data"
    spring = json.loads((data / "quarters/2026-04.json").read_bytes())
    summer = json.loads((data / "quarters/2026-07.json").read_bytes())
    assert spring["tv"]["premiere"][0]["cover_tint"] == "#8a3147"
    assert summer["tv"]["continuing"][0]["cover_tint"] == "#8a3147"
    assert "cover_tint" not in summer["movie"]["premiere"][0]
    assert "cover_tint" not in (data / "catalog/2026.json").read_text("utf-8")
    assert summer.pop("revision") == fingerprint(summer)
    assert builder.build().patch.written == ()
    assert computed == ["#8a3147"]
    cache = builder.state_path
    before = cache.read_bytes()
    for status in ("legacy", "unsafe"):
        state = json.loads(before)
        if status == "legacy":
            del state["cover_tints"]
        else:
            key = next(iter(state["cover_tints"]))
            state["cover_tints"][key] = "url(https://example.invalid/tint)"
        cache.write_text(json.dumps(state), encoding="utf-8")
        assert builder.build().patch.written == ()
        assert cache.read_bytes() == before
    assert computed == ["#8a3147"] * 3


def test_tint_and_both_quarters_roll_back_with_failed_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    builder, database = _build_fixture(tmp_path)
    builder.build()
    site = tmp_path / "dist/site"
    old = {p: p.read_bytes() for p in site.rglob("*") if p.is_file()}
    cache = builder.state_path
    prior = cache.read_bytes()
    _set_preview_fixture_cover(tmp_path, database, 101, large=False)

    def interrupt(*_: object) -> None:
        raise OSError("simulated state write failure")

    with monkeypatch.context() as patch:
        patch.setattr(IncrementalSiteWriter, "_commit_state", interrupt)
        with pytest.raises(BuildError, match="restored"):
            builder.build()
    assert cache.read_bytes() == prior
    assert old == {p: p.read_bytes() for p in site.rglob("*") if p.is_file()}
    builder.build()
    colors = list(json.loads(cache.read_bytes())["cover_tints"].values())
    assert len(colors) == 1 and colors[0] not in ("", "#8a3147")
    for key, kind in (("2026-04", "premiere"), ("2026-07", "continuing")):
        data = (site / f"data/quarters/{key}.json").read_bytes()
        assert json.loads(data)["tv"][kind][0]["cover_tint"] == colors[0]
        manifest = json.loads((site / f"data/offline-v2/{key}.json").read_bytes())
        assert manifest["data_revision"] == hashlib.sha256(data).hexdigest()
    assert builder.build().patch.written == ()


def test_partial_build_keeps_color_for_other_quarters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    builder, database = _build_fixture(tmp_path, include_same_quarter_tv=True)
    _set_preview_fixture_cover(tmp_path, database, 303, large=False)
    builder.build()
    cache = builder.state_path
    colors = json.loads(cache.read_bytes())["cover_tints"]
    assert len(colors) == 2

    def unexpected_read(*args: object) -> None:
        pytest.fail("reopened an unchanged cover")

    monkeypatch.setattr(cover_preview, "_verified_bytes", unexpected_read)
    builder.build(Quarter(2026, 4))
    assert json.loads(cache.read_bytes())["cover_tints"] == colors
    builder.build()
    assert json.loads(cache.read_bytes())["cover_tints"] == colors
