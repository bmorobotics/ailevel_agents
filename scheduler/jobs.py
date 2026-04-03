"""
ARQ-compatible job definitions for ailevel_agents.
These are imported by backend/app/tasks/arq_app.py.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def run_collect_newsapi(ctx: dict[str, Any]) -> None:
    """Collect top headlines from NewsAPI across all configured categories."""
    from ailevel_agents.collectors.news_api import collect_all_categories

    await collect_all_categories()
    logger.info("NewsAPI collection complete")


async def run_parse_pending(ctx: dict[str, Any]) -> None:
    """Extract full content for articles with status='pending'."""
    from ailevel_agents.processors.parser import process_pending_articles

    processed = await process_pending_articles()
    logger.info("Parsed %d pending articles", processed)


async def run_simplify_pending(ctx: dict[str, Any]) -> None:
    """Generate missing article_versions for articles with status='processing'."""
    from ailevel_agents.ai.simplifier import simplify_pending_articles

    count = await simplify_pending_articles()
    logger.info("Simplified %d article-level pairs", count)


async def run_dedup_cleanup(ctx: dict[str, Any]) -> None:
    """Remove stale entries from the Redis recent_titles sorted set."""
    import time

    redis = ctx["redis"]
    cutoff = time.time() - 86_400  # 24 h
    removed = await redis.zremrangebyscore("recent_titles", "-inf", cutoff)
    logger.info("Dedup cleanup: removed %d stale title entries", removed)
