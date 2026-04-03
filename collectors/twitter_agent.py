"""Twitter/X collector — Phase 3, stub for now."""
import logging

logger = logging.getLogger(__name__)


async def collect_twitter_trends(settings, language: str = "en") -> list[str]:
    """Phase 3: Twitter/X API v2 integration.

    Will use the Twitter API v2 /2/tweets/search/recent endpoint filtered by
    news-related trending topics and the given language.

    Returns empty list until Phase 3 is implemented.
    """
    logger.debug(
        "collect_twitter_trends called (Phase 3 stub) language=%s", language
    )
    return []
