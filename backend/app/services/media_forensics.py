"""Bounded, stateless visual evidence investigation; not an authenticity classifier."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import math
import struct
from datetime import datetime, timezone
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageStat, UnidentifiedImageError

MAX_IMAGE_BYTES = 6 * 1024 * 1024
MAX_BASE64_CHARS = 4 * math.ceil(MAX_IMAGE_BYTES / 3)
MAX_REQUEST_BYTES = 2 * MAX_BASE64_CHARS + 8192
MAX_PIXELS = 12_000_000
MAX_SIDE = 8192
PREVIEW_SIDE = 512
FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
HASH_THRESHOLD = 10
DIFF_THRESHOLD = 32


def decode_base64(value: str) -> bytes:
    if not value or len(value) > MAX_BASE64_CHARS:
        raise ValueError("Each encoded image must contain at most 6 MiB of file data.")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid base64 image data.") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Each image must contain 1 byte to 6 MiB of file data.")
    return data


def _encode(image: Image.Image, fmt: str = "PNG", **kwargs: Any) -> bytes:
    out = io.BytesIO()
    # Construct a fresh image so source EXIF, ICC, text and other metadata never
    # ride along with previews or diagnostics.
    clean = Image.new(image.mode, image.size)
    clean.paste(image)
    clean.save(out, format=fmt, **kwargs)
    return out.getvalue()


def _preview_url(image: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(_encode(image)).decode("ascii")


def _metadata(image: Image.Image) -> dict:
    exif = image.getexif()
    orientation = exif.get(274)
    orientation = orientation if isinstance(orientation, int) and 1 <= orientation <= 8 else None
    # Do not expose GPS values, owner name, serials or arbitrary text fields.
    nested = exif.get_ifd(34665) if 34665 in exif else {}
    raw_time = nested.get(36867, exif.get(36867))
    capture = None
    if isinstance(raw_time, str):
        try:
            capture = datetime.strptime(raw_time.strip("\x00 "), "%Y:%m:%d %H:%M:%S").isoformat()
        except ValueError:
            pass
    return {
        "exif_present": bool(exif) or bool(image.info.get("exif")),
        "orientation": orientation,
        "capture_time_as_written": capture,
        "capture_time_zone_verified": False,
        "gps_tag_present": 34853 in exif,
        "icc_profile_present": bool(image.info.get("icc_profile")),
        "software_tag_present": 305 in exif,
        "status": "unverified_file_metadata",
    }


def _visible(rgba: Image.Image) -> Image.Image:
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    background.alpha_composite(rgba)
    return background.convert("RGB")


def _thumbnail(image: Image.Image) -> Image.Image:
    thumb = image.copy()
    thumb.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS)
    return thumb


def _dhash(visible: Image.Image) -> tuple[str, bool]:
    small = visible.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    samples = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())
    code = 0
    for y in range(8):
        for x in range(8):
            code = (code << 1) | int(samples[9*y+x] > samples[9*y+x+1])
    # Uniform/near-uniform samples give misleading collisions.
    return f"{code:016x}", ImageStat.Stat(small).stddev[0] >= 12


def _difference(a: Image.Image, b: Image.Image) -> dict:
    diff = ImageChops.difference(a, b)
    bands = diff.split()
    highest = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    hist = highest.histogram()
    # Fixed mapping: black at zero, orange/white with increasing absolute difference.
    mask = highest.point(lambda p: min(255, p * 4))
    heat = Image.merge("RGB", (mask, mask.point(lambda p: p // 2), mask.point(lambda p: p // 8)))
    return {
        "width": a.width, "height": a.height,
        "mean_absolute_rgb_difference": round(sum(ImageStat.Stat(diff).mean) / 3, 4),
        "changed_pixel_percent": round(100 * sum(hist[DIFF_THRESHOLD:]) / (a.width*a.height), 4),
        "changed_pixel_threshold": DIFF_THRESHOLD,
        "visual_amplification": 4,
        "heatmap": _preview_url(heat),
    }


def _jpeg_preview_residual(preview: Image.Image) -> dict:
    encoded = _encode(preview, "JPEG", quality=90)
    with Image.open(io.BytesIO(encoded), formats=["JPEG"]) as compressed:
        residual = _difference(preview, compressed.convert("RGB"))
    return {**residual, "quality": 90, "method": "jpeg_preview_recompression_residual"}


def decode_still_image(data: bytes, declared_mime: str | None = None) -> tuple[str, int, int, dict, Image.Image]:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Each image must contain 1 byte to 6 MiB of file data.")
    try:
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
            fmt = image.format
            if fmt not in FORMATS:
                raise ValueError("Only JPEG, PNG and WebP files are supported.")
            if declared_mime and declared_mime != FORMATS[fmt]:
                raise ValueError("Declared image type does not match the decoded file.")
            width, height = image.size
            if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
                raise ValueError("Image exceeds the 12-megapixel or 8192-pixel side limit.")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Animated or multi-frame images are not supported.")
            image.verify()
        with Image.open(io.BytesIO(data), formats=[fmt]) as image:
            image.load()
            metadata = _metadata(image)
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
        return fmt, width, height, metadata, rgba
    except Image.DecompressionBombError as exc:
        raise ValueError("Image exceeds safe decode limits.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, TypeError, KeyError, IndexError, OverflowError, struct.error) as exc:
        raise ValueError("Unsupported, malformed or truncated image.") from exc


def inspect_image(data: bytes, declared_mime: str | None = None) -> tuple[dict, Image.Image]:
    fmt, width, height, metadata, rgba = decode_still_image(data, declared_mime)
    # Canonical decoded raster identity includes dimensions and alpha values.
    raster = hashlib.sha256(struct.pack(">II", *rgba.size))
    raster.update(rgba.tobytes())
    visible = _visible(rgba)
    normalized_size = rgba.size
    preview = _thumbnail(visible)
    dhash, detail = _dhash(preview)
    result = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "raster_sha256": raster.hexdigest(),
        "dhash64": dhash, "dhash_detail_sufficient": detail,
        "byte_count": len(data), "format": fmt, "mime": FORMATS[fmt],
        "width": width, "height": height,
        "normalized_width": normalized_size[0], "normalized_height": normalized_size[1],
        "metadata": metadata, "preview": _preview_url(preview),
        "jpeg_residual": _jpeg_preview_residual(preview) if fmt == "JPEG" else None,
    }
    return result, preview


def prepare_ocr_image(data: bytes, declared_mime: str) -> bytes:
    """Decode and re-encode only a bounded, metadata-free visible raster."""
    _, _, _, _, rgba = decode_still_image(data, declared_mime)
    visible = _visible(rgba)
    visible.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    result = _encode(visible, "JPEG", quality=92)
    if len(result) > MAX_IMAGE_BYTES:
        raise ValueError("Prepared OCR image exceeds the upload limit.")
    return result


def analyze_media(image: bytes, *, image_mime: str | None = None,
                  reference: bytes | None = None, reference_mime: str | None = None,
                  provenance: str = "submitted") -> dict:
    primary, primary_preview = inspect_image(image, image_mime)
    other = comparison = None
    if reference is not None:
        other, other_preview = inspect_image(reference, reference_mime)
        distance = (int(primary["dhash64"], 16) ^ int(other["dhash64"], 16)).bit_count()
        a_ratio = primary["normalized_width"] / primary["normalized_height"]
        b_ratio = other["normalized_width"] / other["normalized_height"]
        aspect_compatible = max(a_ratio, b_ratio) / min(a_ratio, b_ratio) <= 1.02
        same_size = (primary["normalized_width"], primary["normalized_height"]) == (other["normalized_width"], other["normalized_height"])
        detail = primary["dhash_detail_sufficient"] and other["dhash_detail_sufficient"]
        if primary["sha256"] == other["sha256"]:
            relation = "identical_file"
        elif primary["raster_sha256"] == other["raster_sha256"]:
            relation = "identical_decoded_raster"
        elif detail and aspect_compatible and distance <= HASH_THRESHOLD:
            relation = "visual_similarity_candidate"
        else:
            relation = "no_near_match_signal"
        comparison = {
            "relation": relation, "dhash_distance": distance, "dhash_bits": 64,
            "candidate_max_distance": HASH_THRESHOLD,
            "detail_sufficient": detail, "aspect_compatible": aspect_compatible,
            "same_normalized_dimensions": same_size,
            "difference": _difference(primary_preview, other_preview) if same_size else None,
        }
    return {
        "version": "media-forensics-v1", "provenance": provenance,
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "image": primary, "reference": other, "comparison": comparison,
        "limits": {"max_bytes_per_image": MAX_IMAGE_BYTES, "max_pixels_per_image": MAX_PIXELS, "preview_max_side": PREVIEW_SIDE},
        "limitations": [
            "SHA-256 identifies submitted bytes; decoded raster hash identifies orientation-normalized RGBA including dimensions. Neither establishes the original source, chronology, authenticity or truth.",
            "dHash measures coarse grayscale similarity only; collisions, crops, rotation and visually unrelated matches are possible. The candidate threshold is a heuristic, not calibrated accuracy.",
            "Metadata is editable, missing or wrong. Capture time is displayed as written without a verified time zone; GPS coordinates and identifiers are not returned.",
            "Difference maps compare visible RGB previews on a white background only when normalized dimensions match. Differences may be caused by editing, ordinary compression, color, lighting or misalignment.",
            "JPEG preview recompression residuals use a fixed quality of 90 on a bounded thumbnail; ordinary compression creates residuals. This is a diagnostic, not an ELA-based manipulation verdict.",
            "No C2PA signature validation, reverse-image search, AI-generation/deepfake classification, video/audio analysis or external provider lookup is performed. No files or reports are persisted by this endpoint.",
        ],
    }


def _poster(hours: str) -> Image.Image:
    image = Image.new("RGB", (720, 480), "#eef2f7")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, 696, 456), radius=24, fill="#ffffff")
    draw.rounded_rectangle((42, 42, 678, 148), radius=15, fill="#17365d")
    draw.text((64, 60), "FICTIONAL NOTICE", font=ImageFont.load_default(size=24), fill="#dbeafe")
    draw.text((64, 96), "METRO SERVICE", font=ImageFont.load_default(size=32), fill="#ffffff")
    draw.line((75, 215, 645, 215), fill="#2563eb", width=8)
    for x in (95, 260, 455, 625):
        draw.ellipse((x-14, 201, x+14, 229), fill="#ffffff", outline="#2563eb", width=5)
    draw.text((65, 257), "Scheduled maintenance", font=ImageFont.load_default(size=27), fill="#334155")
    draw.rounded_rectangle((65, 306, 655, 396), radius=12, fill="#e0e7ff")
    draw.text((90, 319), f"{hours} HOURS", font=ImageFont.load_default(size=52), fill="#1e3a8a")
    draw.text((65, 417), "DEMO ONLY - not a real transit announcement", font=ImageFont.load_default(size=17), fill="#475569")
    return image


def synthetic_media(scenario: str = "edited") -> dict:
    original = _poster("2")
    if scenario == "edited":
        reference, image = _encode(original), _encode(_poster("24"))
        expected = "The fictional notice's duration was changed from 2 to 24 hours."
    elif scenario == "recompressed":
        reference = _encode(original, "JPEG", quality=92)
        with Image.open(io.BytesIO(reference), formats=["JPEG"]) as prior:
            image = _encode(prior.convert("RGB"), "JPEG", quality=55)
        expected = "The same fictional notice was JPEG-recompressed; no wording was intentionally edited."
    elif scenario == "identical":
        reference = image = _encode(original)
        expected = "Both inputs are exactly the same file bytes."
    else:
        raise ValueError("Unknown fictional scenario.")
    return {**analyze_media(image, reference=reference, provenance="synthetic"),
            "scenario": scenario, "demo_ground_truth": expected}
