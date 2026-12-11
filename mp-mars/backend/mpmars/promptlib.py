"""Loads prompts/*.md and fills in {placeholders} with literal string replacement
(not str.format) because several prompts contain literal JSON braces in their
RULES text that would otherwise be mis-parsed as format fields.
"""
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent / "prompts"


def render(name: str, **kwargs) -> str:
    path = PROMPTS_DIR / f"{name}.md"
    template = path.read_text(encoding="utf-8")
    for key, value in kwargs.items():
        template = template.replace("{" + key + "}", str(value))
    return template
