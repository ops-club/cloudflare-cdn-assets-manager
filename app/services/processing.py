import io
from PIL import Image
from app.config import settings

ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
}

MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

# Pillow format name → expected MIME type
_PILLOW_FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}


def validate_file(data: bytes, filename: str, content_type: str) -> None:
    if content_type not in ALLOWED_MIME_TYPES:
        raise ValueError(f"Unsupported file type: {content_type}")
    max_bytes = settings.max_file_size_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise ValueError(
            f"File too large: {len(data) // 1024} KB (max {settings.max_file_size_mb} MB)"
        )
    # Magic-byte verification: open with Pillow to detect the actual format
    try:
        img = Image.open(io.BytesIO(data))
        actual_mime = _PILLOW_FORMAT_TO_MIME.get(img.format or "")
    except Exception as exc:
        raise ValueError(f"Invalid or unreadable image file: {exc}")
    if actual_mime is None:
        raise ValueError(f"Unrecognised image format: {img.format!r}")
    if actual_mime != content_type:
        raise ValueError(
            f"File content is {actual_mime!r} but declared as {content_type!r}"
        )


def get_image_dimensions(data: bytes) -> tuple[int, int]:
    """Returns (width, height) or (0, 0) on failure."""
    try:
        img = Image.open(io.BytesIO(data))
        return img.size
    except Exception:
        return 0, 0


def _to_rgb(img: Image.Image) -> Image.Image:
    """Flatten transparency for formats that don't support it (JPEG)."""
    if img.mode in ("RGBA", "P", "LA"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "RGBA":
            bg.paste(img, mask=img.split()[3])
        elif img.mode == "LA":
            bg.paste(img.convert("RGB"))
        else:
            bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[3])
        return bg
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def create_thumbnail(data: bytes, max_size: int = None) -> bytes:
    """Resize image to thumbnail, always returns JPEG bytes."""
    if max_size is None:
        max_size = settings.thumbnail_max_size
    img = Image.open(io.BytesIO(data))
    img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    img = _to_rgb(img)
    output = io.BytesIO()
    img.save(output, format="JPEG", quality=85, optimize=True)
    return output.getvalue()


def create_webp(data: bytes, quality: int = 85) -> bytes:
    """Convert image to WebP, preserving transparency where possible."""
    img = Image.open(io.BytesIO(data))
    # WebP supports RGBA natively; only flatten palette mode
    if img.mode == "P":
        img = img.convert("RGBA")
    elif img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")
    output = io.BytesIO()
    img.save(output, format="WEBP", quality=quality, method=4)
    return output.getvalue()
