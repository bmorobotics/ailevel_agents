"""Image processor — download, resize to 800x450 WebP, upload to Cloudflare R2."""
import io
import logging

import httpx
from PIL import Image

logger = logging.getLogger(__name__)

# Target dimensions and format
_TARGET_WIDTH = 800
_TARGET_HEIGHT = 450
_WEBP_QUALITY = 82  # good balance between quality and file size

# Max raw image download size (bytes) — reject anything larger to avoid memory abuse
_MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

# R2 bucket / CDN settings are passed via r2_client attributes:
#   r2_client.bucket_name  — R2 bucket name
#   r2_client.cdn_base_url — public CDN base URL (e.g. https://cdn.example.com)
#   r2_client.put_object(key, data, content_type) — upload coroutine


async def process_article_image(
    r2_client,
    article_id: str,
    raw_image_url: str,
) -> str | None:
    """Download, resize, convert and upload an article thumbnail.

    Steps:
    1. Download the raw image with httpx.
    2. Open with Pillow, resize to 800x450 (center-crop to preserve aspect).
    3. Convert to WebP.
    4. Upload to Cloudflare R2 under ``images/articles/{article_id}.webp``.
    5. Return the CDN URL, or None on any failure.
    """
    raw_bytes = await _download_image(raw_image_url)
    if raw_bytes is None:
        return None

    webp_bytes = _resize_and_convert(raw_bytes)
    if webp_bytes is None:
        return None

    object_key = f"images/articles/{article_id}.webp"
    cdn_url = await _upload_to_r2(r2_client, object_key, webp_bytes)
    return cdn_url


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


async def _download_image(url: str) -> bytes | None:
    """Download image bytes from a URL, enforcing a size cap."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; ailevel-agents/1.0; +https://ailevel.app)"
        )
    }
    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=True,
            headers=headers,
        ) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()

                content_length = int(response.headers.get("content-length", 0))
                if content_length > _MAX_DOWNLOAD_BYTES:
                    logger.warning(
                        "Image too large (%d bytes) at url=%s; skipping",
                        content_length,
                        url,
                    )
                    return None

                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes(chunk_size=65_536):
                    total += len(chunk)
                    if total > _MAX_DOWNLOAD_BYTES:
                        logger.warning(
                            "Image exceeded size cap while streaming url=%s; skipping",
                            url,
                        )
                        return None
                    chunks.append(chunk)

                return b"".join(chunks)

    except httpx.HTTPStatusError as exc:
        logger.error(
            "HTTP %s downloading image url=%s", exc.response.status_code, url
        )
    except httpx.RequestError as exc:
        logger.error("Request error downloading image url=%s: %s", url, exc)
    return None


def _resize_and_convert(raw_bytes: bytes) -> bytes | None:
    """Resize image to 800x450 with center-crop and encode as WebP."""
    try:
        img = Image.open(io.BytesIO(raw_bytes))

        # Convert palette / RGBA to RGB for WebP compatibility
        if img.mode in ("RGBA", "P", "LA"):
            background = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            background.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")

        # Center-crop to the target aspect ratio first
        target_ratio = _TARGET_WIDTH / _TARGET_HEIGHT
        src_w, src_h = img.size
        src_ratio = src_w / src_h

        if src_ratio > target_ratio:
            # Image is wider than target — crop sides
            new_w = int(src_h * target_ratio)
            left = (src_w - new_w) // 2
            img = img.crop((left, 0, left + new_w, src_h))
        elif src_ratio < target_ratio:
            # Image is taller than target — crop top/bottom
            new_h = int(src_w / target_ratio)
            top = (src_h - new_h) // 2
            img = img.crop((0, top, src_w, top + new_h))

        # Resize to exact target dimensions
        img = img.resize((_TARGET_WIDTH, _TARGET_HEIGHT), Image.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=_WEBP_QUALITY, method=4)
        return buf.getvalue()

    except Exception as exc:  # noqa: BLE001
        logger.error("Pillow resize/convert error: %s", exc)
        return None


async def _upload_to_r2(r2_client, object_key: str, data: bytes) -> str | None:
    """Upload bytes to Cloudflare R2 and return the CDN URL."""
    try:
        await r2_client.put_object(
            key=object_key,
            data=data,
            content_type="image/webp",
        )
        cdn_url = f"{r2_client.cdn_base_url.rstrip('/')}/{object_key}"
        logger.info("Uploaded image to R2: key=%s size=%d url=%s", object_key, len(data), cdn_url)
        return cdn_url
    except Exception as exc:  # noqa: BLE001
        logger.error("R2 upload failed for key=%s: %s", object_key, exc)
        return None
