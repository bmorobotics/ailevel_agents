import hashlib
import pathlib

PROMPTS_DIR = pathlib.Path(__file__).parent.parent / "prompts"


def load_prompt(name: str, version: str = "v1") -> str:
    path = PROMPTS_DIR / f"{name}_{version}.txt"
    return path.read_text(encoding="utf-8")


def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


async def simplify_to_level(
    llm_service,
    article_body: str,
    level: str,
    version: str = "v1",
) -> dict:
    """Simplify article to CEFR level. Returns {"title", "body", "prompt_hash"}."""
    prompt_text = load_prompt(f"simplify_{level.lower()}", version)
    filled = prompt_text.replace("{article_text}", article_body[:4000])
    p_hash = prompt_hash(prompt_text)

    result = await llm_service.complete_json(filled)
    return {
        "title": result.get("title", ""),
        "body": result.get("body", ""),
        "prompt_hash": p_hash,
        "prompt_version": version,
    }
