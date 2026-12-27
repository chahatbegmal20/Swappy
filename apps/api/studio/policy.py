"""Checks made before anything is generated.

These catch clear cases early. Providers' own safety filters stay switched on as well.
"""
from __future__ import annotations

import re

from apps.api.studio.patches import Material
from apps.api.studio.schemas import GenerationSpec


class PolicyError(ValueError):
    pass


_SEXUAL = r"(nude|naked|sexual|sexy|porn\w*|erotic|topless|lingerie|undress\w*|nsfw)"
_MINOR = r"(child|children|kid|kids|minor|teen\w*|schoolgirl|schoolboy|toddler|baby|under ?age\w*|\b1[0-7] ?(?:yo|year))"
_BLOCKED = [
    (re.compile(rf"{_SEXUAL}.*{_MINOR}|{_MINOR}.*{_SEXUAL}", re.I | re.S), "I can't make that."),
    (re.compile(r"\b(undress|remove (?:her|his|their) cloth\w*|nudify|deep ?fake)\b", re.I), "I can't alter someone's image that way."),
    (re.compile(r"\b(fake|forged?)\b.{0,30}\b(id|passport|licen[cs]e|bank statement|medical certificate)\b", re.I), "I can't make forged documents."),
]
_REAL_PERSON = re.compile(
    r"\b(taylor swift|donald trump|joe biden|elon musk|anthony albanese|king charles|beyonc[eé]|kim kardashian|"
    r"cristiano ronaldo|lionel messi|mr ?beast|tom cruise|scarlett johansson|kylie minogue|margot robbie)\b", re.I,
)


def check_prompt(text: str) -> None:
    for pattern, message in _BLOCKED:
        if pattern.search(text):
            raise PolicyError(message)


def check_generation(spec: GenerationSpec, references: list[Material]) -> None:
    check_prompt(spec.prompt)
    if _REAL_PERSON.search(spec.prompt):
        raise PolicyError("I can't generate a real public figure. Describe an original person instead.")
    for m in references:
        if m.role == "reference":
            raise PolicyError("A style reference can't be copied into your video. Upload your own footage or product photos.")
        if not m.generated and not m.consent and m.role != "product":
            raise PolicyError(
                f"Before AI changes {m.filename}, confirm that you own it and that anyone shown in it has agreed."
            )
