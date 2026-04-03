"""Topic classifier using LLM."""
import logging

logger = logging.getLogger(__name__)

VALID_TOPICS = [
    "technology",
    "science",
    "business",
    "health",
    "sports",
    "entertainment",
    "world",
    "politics",
]

CLASSIFY_PROMPT = """Classify this news article into exactly one category:
technology | science | business | health | sports | entertainment | world | politics

Article title: {title}
Article excerpt: {excerpt}

Reply with valid JSON only, no markdown, no explanation.
Format: {{"topic": "category_name"}}"""

_MAX_EXCERPT_CHARS = 600


async def classify_topic(llm_service, title: str, body: str) -> str:
    """Classify an article's topic using the LLM.

    Returns a topic string from VALID_TOPICS.
    Defaults to 'world' on any failure.
    """
    excerpt = body[:_MAX_EXCERPT_CHARS].strip()
    if len(body) > _MAX_EXCERPT_CHARS:
        excerpt += "..."

    prompt = CLASSIFY_PROMPT.format(title=title, excerpt=excerpt)

    try:
        result: dict = await llm_service.complete_json(prompt)
        topic = result.get("topic", "").lower().strip()

        if topic in VALID_TOPICS:
            return topic

        logger.warning(
            "LLM returned invalid topic=%r for title=%r; defaulting to 'world'",
            topic,
            title,
        )
        return "world"

    except Exception as exc:  # noqa: BLE001
        logger.error(
            "classify_topic failed for title=%r: %s; defaulting to 'world'",
            title,
            exc,
        )
        return "world"
