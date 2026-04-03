"""NewsAPI collector — fetches top headlines by category."""
import hashlib
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

CATEGORIES = [
    "technology",
    "science",
    "business",
    "health",
    "sports",
    "entertainment",
    "world",
]

NEWSAPI_BASE_URL = "https://newsapi.org/v2/top-headlines"


def _compute_url_hash(url: str) -> str:
    """Compute SHA-256 hash of URL for deduplication."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


async def collect_from_newsapi(
    db_session: AsyncSession,
    settings,
    category: str,
    page_size: int = 20,
) -> list[str]:
    """Fetch articles from NewsAPI for a given category.

    Returns list of new article IDs that were inserted into the DB.
    Skips articles whose URL hash already exists (deduplication).
    """
    # Import here to avoid circular imports with the backend models package.
    # Adjust the import path to wherever your SQLAlchemy Article model lives.
    try:
        from app.models.article import Article  # type: ignore[import]
    except ImportError:
        # Allow running collectors standalone with a minimal stub for testing.
        Article = None  # type: ignore[assignment]

    if category not in CATEGORIES:
        raise ValueError(
            f"Invalid category '{category}'. Must be one of: {CATEGORIES}"
        )

    params = {
        "apiKey": settings.NEWSAPI_KEY,
        "category": category,
        "language": "en",
        "pageSize": page_size,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(NEWSAPI_BASE_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        logger.error(
            "NewsAPI HTTP error for category=%s: %s %s",
            category,
            exc.response.status_code,
            exc.response.text,
        )
        return []
    except httpx.RequestError as exc:
        logger.error("NewsAPI request error for category=%s: %s", category, exc)
        return []

    articles_data = data.get("articles", [])
    if not articles_data:
        logger.info("NewsAPI returned 0 articles for category=%s", category)
        return []

    inserted_ids: list[str] = []

    for item in articles_data:
        url: str | None = item.get("url")
        if not url or url == "https://removed.com":
            continue

        url_hash = _compute_url_hash(url)

        # --- DB duplicate check ---
        if Article is not None:
            existing = await db_session.execute(
                select(Article).where(Article.url_hash == url_hash)
            )
            if existing.scalar_one_or_none() is not None:
                logger.debug("Skipping duplicate URL hash=%s", url_hash)
                continue

        # --- Build new Article row ---
        published_at_raw: str | None = item.get("publishedAt")
        try:
            published_at = (
                datetime.fromisoformat(published_at_raw.replace("Z", "+00:00"))
                if published_at_raw
                else datetime.now(timezone.utc)
            )
        except ValueError:
            published_at = datetime.now(timezone.utc)

        source_name: str = (item.get("source") or {}).get("name", "Unknown")

        if Article is not None:
            article = Article(
                url=url,
                url_hash=url_hash,
                title=item.get("title") or "",
                description=item.get("description") or "",
                raw_image_url=item.get("urlToImage"),
                source_name=source_name,
                category=category,
                published_at=published_at,
                collected_at=datetime.now(timezone.utc),
                status="pending",
            )
            db_session.add(article)
            try:
                await db_session.flush()  # assigns article.id without committing
                inserted_ids.append(str(article.id))
            except Exception as exc:  # noqa: BLE001
                logger.error("DB flush error for url=%s: %s", url, exc)
                await db_session.rollback()
                continue
        else:
            # Standalone / test mode: return hashes as IDs
            inserted_ids.append(url_hash)

    if Article is not None and inserted_ids:
        try:
            await db_session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.error("DB commit error: %s", exc)
            await db_session.rollback()
            return []

    logger.info(
        "NewsAPI category=%s: fetched=%d inserted=%d",
        category,
        len(articles_data),
        len(inserted_ids),
    )
    return inserted_ids
