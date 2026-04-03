"""Content extractor using trafilatura with readability-lxml fallback."""
import logging
from dataclasses import dataclass

import httpx
import trafilatura
from trafilatura.settings import use_config

logger = logging.getLogger(__name__)

# Trafilatura config: be lenient and fetch images metadata
_TRAF_CONFIG = use_config()
_TRAF_CONFIG.set("DEFAULT", "EXTRACTION_TIMEOUT", "30")


@dataclass
class ParsedContent:
    title: str
    body: str
    publish_date: str | None
    top_image: str | None


async def extract_full_content(url: str) -> ParsedContent | None:
    """Extract full article text from URL.

    Strategy:
    1. Download HTML with httpx (respects async event loop).
    2. Extract with trafilatura (best recall for news sites).
    3. Fall back to readability-lxml if trafilatura returns empty body.
    4. Return None if both methods fail.
    """
    html: str | None = await _download_html(url)
    if not html:
        logger.warning("Failed to download HTML for url=%s", url)
        return None

    # --- Primary: trafilatura ---
    parsed = _extract_with_trafilatura(html, url)
    if parsed and parsed.body.strip():
        return parsed

    # --- Fallback: readability-lxml ---
    parsed = _extract_with_readability(html, url)
    if parsed and parsed.body.strip():
        logger.debug("Used readability fallback for url=%s", url)
        return parsed

    logger.warning("Both extractors returned empty body for url=%s", url)
    return None


async def _download_html(url: str) -> str | None:
    """Download raw HTML using httpx with a browser-like User-Agent."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        async with httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            headers=headers,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.text
    except httpx.HTTPStatusError as exc:
        logger.error("HTTP %s fetching url=%s", exc.response.status_code, url)
    except httpx.RequestError as exc:
        logger.error("Request error fetching url=%s: %s", url, exc)
    return None


def _extract_with_trafilatura(html: str, url: str) -> ParsedContent | None:
    """Run trafilatura extraction and return a ParsedContent if successful."""
    try:
        result = trafilatura.extract(
            html,
            url=url,
            include_images=True,
            include_tables=False,
            no_fallback=False,
            config=_TRAF_CONFIG,
            output_format="xml",  # gives us metadata fields
        )
        if not result:
            return None

        # Parse the XML output for structured metadata
        import xml.etree.ElementTree as ET  # noqa: PLC0415

        try:
            root = ET.fromstring(result)
            title = root.findtext("head/title") or ""
            date = root.findtext("head/date") or None
            body_el = root.find("body")
            body_text = (
                ET.tostring(body_el, encoding="unicode", method="text")
                if body_el is not None
                else ""
            )
            # Top image: trafilatura embeds <graphic> elements
            top_image: str | None = None
            if body_el is not None:
                graphic = body_el.find(".//graphic")
                if graphic is not None:
                    top_image = graphic.get("src")

            return ParsedContent(
                title=title.strip(),
                body=body_text.strip(),
                publish_date=date,
                top_image=top_image,
            )
        except ET.ParseError:
            # Fallback: plain text mode
            plain = trafilatura.extract(html, url=url, include_images=False)
            if plain:
                return ParsedContent(
                    title="",
                    body=plain.strip(),
                    publish_date=None,
                    top_image=None,
                )
    except Exception as exc:  # noqa: BLE001
        logger.error("trafilatura error for url=%s: %s", url, exc)
    return None


def _extract_with_readability(html: str, url: str) -> ParsedContent | None:
    """Use readability-lxml as a fallback extractor."""
    try:
        from readability import Document  # type: ignore[import]
        from lxml import html as lxml_html  # type: ignore[import]  # noqa: PLC0415

        doc = Document(html, url=url)
        title: str = doc.title() or ""
        summary_html: str = doc.summary()

        # Strip HTML tags to get plain text
        tree = lxml_html.fromstring(summary_html)
        body_text: str = tree.text_content()

        if not body_text.strip():
            return None

        return ParsedContent(
            title=title.strip(),
            body=body_text.strip(),
            publish_date=None,
            top_image=None,
        )
    except ImportError:
        logger.warning(
            "readability-lxml not installed; fallback unavailable for url=%s", url
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("readability error for url=%s: %s", url, exc)
    return None
