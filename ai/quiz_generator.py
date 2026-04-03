import pathlib

PROMPTS_DIR = pathlib.Path(__file__).parent.parent / "prompts"


async def generate_quiz(
    llm_service,
    article_body: str,
    level: str,
    version: str = "v1",
) -> list[dict]:
    """Generate 5 quiz questions for an article at given CEFR level."""
    prompt_path = PROMPTS_DIR / f"quiz_{version}.txt"
    prompt = prompt_path.read_text(encoding="utf-8")
    filled = (
        prompt
        .replace("{article_text}", article_body[:3000])
        .replace("{level}", level)
    )

    result = await llm_service.complete_json(filled)

    if isinstance(result, list):
        return result
    if isinstance(result, dict) and "questions" in result:
        return result["questions"]
    return []
