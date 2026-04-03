"""Deduplication using URL hash (DB) + Redis sorted set for title similarity."""
import hashlib
import logging
import time
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# Redis key for the sorted set of recent article titles
_REDIS_KEY = "recent_titles"

# Titles older than this (seconds) are pruned from the sorted set
_TTL_SECONDS = 86_400  # 24 hours

# Similarity ratio above which two titles are considered duplicates
_SIMILARITY_THRESHOLD = 0.85


async def url_hash(url: str) -> str:
    """Return SHA-256 hex digest of the given URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


async def is_duplicate(
    redis_client,
    db_session: AsyncSession,
    url: str,
    title: str,
) -> bool:
    """Check whether an article is a duplicate.

    Two-stage check:
    1. SHA-256 URL hash looked up in the Article table (exact-match dedup).
    2. Title similarity against recent titles stored in a Redis sorted set
       (catches re-published / lightly edited articles).

    Side-effect: if the article is NOT a duplicate, its title is added to
    the Redis sorted set with the current Unix timestamp as the score.
    """
    hash_val = await url_hash(url)

    # --- Stage 1: DB URL-hash check ---
    try:
        from app.models.article import Article  # type: ignore[import]

        result = await db_session.execute(
            select(Article).where(Article.url_hash == hash_val)
        )
        if result.scalar_one_or_none() is not None:
            logger.debug("URL hash duplicate detected: hash=%s url=%s", hash_val, url)
            return True
    except ImportError:
        # Running outside the backend app; skip the DB check.
        pass
    except Exception as exc:  # noqa: BLE001
        logger.error("DB url-hash check failed for url=%s: %s", url, exc)

    # --- Stage 2: Redis title-similarity check ---
    now = time.time()
    cutoff = now - _TTL_SECONDS

    try:
        # Remove entries older than 24 hours
        await redis_client.zremrangebyscore(_REDIS_KEY, "-inf", cutoff)

        # Fetch all recent titles (score = timestamp)
        recent: list[bytes] = await redis_client.zrange(_REDIS_KEY, 0, -1)

        title_lower = title.lower().strip()
        for raw in recent:
            candidate = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            ratio = SequenceMatcher(
                None, title_lower, candidate.lower().strip()
            ).ratio()
            if ratio >= _SIMILARITY_THRESHOLD:
                logger.debug(
                    "Title similarity duplicate: ratio=%.3f title=%r candidate=%r",
                    ratio,
                    title,
                    candidate,
                )
                return True

        # Not a duplicate — record the title in the sorted set
        await redis_client.zadd(_REDIS_KEY, {title: now})

    except Exception as exc:  # noqa: BLE001
        logger.error(
            "Redis dedup check failed for title=%r: %s; treating as non-duplicate",
            title,
            exc,
        )

    return False
