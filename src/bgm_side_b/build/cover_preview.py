"""Preview identity and bounded WebP generation."""

from __future__ import annotations

import hashlib
import math
import re
import warnings
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import PIL
from PIL import Image, ImageOps, features

from bgm_side_b.build.errors import BuildError
from bgm_side_b.build.fingerprint import fingerprint
from bgm_side_b.build.site_projection import CoverFact
from bgm_side_b.media import MAX_COVER_EDGE, MAX_IMAGE_BYTES

_COVER_URL = re.compile(r"covers/([1-9][0-9]*)\.webp\?v=([0-9a-f]{64})")
ORIGINAL_COVER_PATH = re.compile(r"covers/[1-9][0-9]*\.webp")
PREVIEW_PATH = re.compile(r"covers/previews/[0-9a-f]{64}\.webp")
COVER_PREVIEW_RULE = {
    "version": 1,
    "max_edge": 640,
    "quality": 78,
    "method": 6,
    "exact": True,
    "resampling": "LANCZOS",
    "orientation": "exif-transpose",
    "color": "RGB-or-RGBA-preserve-ICC",
    "fallback": "original-bytes-small-animated-no-byte-benefit",
    "pillow": PIL.__version__,
    "webp": features.version("webp"),
}


def cover_preview_rule_id() -> str:
    return fingerprint(COVER_PREVIEW_RULE)


def cover_preview_path(cover: object, *, rule: str | None = None) -> str | None:
    match = _COVER_URL.fullmatch(cover) if isinstance(cover, str) else None
    if match is None:
        return None
    identity_input = f"{rule or cover_preview_rule_id()}\n{match[2]}".encode("ascii")
    identity = hashlib.sha256(identity_input).hexdigest()
    return f"covers/previews/{identity}.webp"


@contextmanager
def _decoded_image(content: bytes) -> Iterator[Image.Image]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if (
                    image.format != "WEBP"
                    or min(image.size) <= 0
                    or max(image.size) > MAX_COVER_EDGE
                ):
                    raise BuildError("preview source is not a bounded verified WebP")
                image.load()
                yield image
    except (
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise BuildError("preview image cannot be safely decoded") from error


def validate_preview_image(content: bytes) -> None:
    with _decoded_image(content):
        pass


def _verified_bytes(source: Path, content_hash: str, size_bytes: int) -> bytes:
    if size_bytes <= 0 or size_bytes > MAX_IMAGE_BYTES:
        raise BuildError("preview source exceeds the cover byte limit")
    try:
        with source.open("rb") as stream:
            content = stream.read(MAX_IMAGE_BYTES + 1)
    except OSError as error:
        raise BuildError("preview source is unavailable") from error
    if (
        len(content) != size_bytes
        or hashlib.sha256(content).hexdigest() != content_hash
    ):
        raise BuildError("preview source identity is invalid")
    return content


def valid_cover_tint(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-f]{6}", value) is not None


def _sample_tint(image: Image.Image) -> str:
    """Pick one coherent hue rather than averaging complementary colors to gray."""
    bands: dict[int, list[int]] = {}
    for row in range(12):
        for column in range(8):
            pixel = image.getpixel((
                (2 * column + 1) * image.width // 16,
                (2 * row + 1) * image.height // 24,
            ))
            r, g, b = pixel[:3]
            chroma = max(r, g, b) - min(r, g, b)
            if chroma < 24 or (len(pixel) == 4 and pixel[3] < 128):
                continue
            angle = math.atan2(math.sqrt(3) * (g - b), 2 * r - g - b)
            band = round(6 * angle / math.pi) % 12
            totals = bands.setdefault(band, [0, 0, 0, 0])
            totals[0] += r * chroma
            totals[1] += g * chroma
            totals[2] += b * chroma
            totals[3] += chroma
    if not bands:
        return ""
    *rgb, weight = max(bands.values(), key=lambda values: values[3])
    if weight < 320:  # A single saturated pixel cannot color a neutral image.
        return ""
    return "#" + "".join(f"{round(channel / weight):02x}" for channel in rgb)


class CoverTints:
    """Keep only current, verified cover identities in the next build state."""

    def __init__(self, previous: Mapping[str, str]) -> None:
        self._values = dict(previous)

    def _cached(self, key: str) -> str | None:
        value = self._values.get(key)
        return value if value == "" or valid_cover_tint(value) else None

    def resolve(self, cover: CoverFact) -> str | None:
        key = f"v1:{cover.content_hash}"
        value = self._cached(key)
        if value is None:
            content = _verified_bytes(
                cover.source_path, cover.content_hash, cover.size_bytes
            )
            with _decoded_image(content) as image:
                value = _sample_tint(image)
            self._values[key] = value
        return value or None

    def snapshot(self, digests: Iterable[str]) -> dict[str, str]:
        """Include retained packages too, without opening their covers."""
        keys = {f"v1:{digest}" for digest in digests}
        return {key: color for key in keys if (color := self._cached(key)) is not None}


def cover_preview_bytes(source: Path, content_hash: str, size_bytes: int) -> bytes:
    content = _verified_bytes(source, content_hash, size_bytes)
    with _decoded_image(content) as source_image:
        try:
            edge = int(COVER_PREVIEW_RULE["max_edge"])
            if max(source_image.size) <= edge or source_image.is_animated:
                return content
            image = ImageOps.exif_transpose(source_image)
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(
                output,
                format="WEBP",
                quality=int(COVER_PREVIEW_RULE["quality"]),
                method=int(COVER_PREVIEW_RULE["method"]),
                exact=bool(COVER_PREVIEW_RULE["exact"]),
                icc_profile=source_image.info.get("icc_profile", b""),
            )
            preview = output.getvalue()
        except (OSError, ValueError) as error:
            raise BuildError("preview encoding failed") from error
    validate_preview_image(preview)
    return preview if len(preview) < len(content) else content
