"""Paid-plan scorecard from Qwen.

Platinum, Radiant, Business, and Business Plus send the project, its files,
and the live trend list to Qwen. Silver and free accounts do not call this.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from fastapi import HTTPException, status

from apps.api.core.config import settings
from apps.api.models.database import User
from apps.api.services.agent_service import (
    _daily_limit_for,
    _map_groq_response,
    _post_chat,
    bump_daily_quota,
    ensure_daily_quota,
)
from apps.api.services.subscription_service import normalize_plan, uses_qwen_analysis

logger = logging.getLogger(__name__)

QWEN_MODEL = "qwen/qwen3.8-27b"
SCORE_KEYS = (
    "trend_alignment",
    "virality_probability",
    "audience_fit",
    "novelty",
    "competitiveness",
    "launch_timing",
    "trend_creation_probability",
    "overall_viability",
)
LIST_KEYS = ("trend_factors", "audience_factors", "content_factors", "timing_factors")
REC_KEYS = ("improvements", "target_audiences", "best_platforms", "timing_advice")

_INSTRUCTION = """You are Swappy's analyst for a paid plan. Read the project, the live trends, and any image, then score the content.

Return one JSON object and nothing else. Scores are numbers from 0 to 1.
Use the live trends for trend_alignment, trend_creation_probability, and timing. Do not invent metrics that the context does not support. If a file name is all you have, say so in content_factors.

Shape:
{
  "trend_alignment": 0.0,
  "virality_probability": 0.0,
  "audience_fit": 0.0,
  "novelty": 0.0,
  "competitiveness": 0.0,
  "launch_timing": 0.0,
  "trend_creation_probability": 0.0,
  "overall_viability": 0.0,
  "explanations": {
    "trend_factors": ["short sentence"],
    "audience_factors": ["short sentence"],
    "content_factors": ["short sentence"],
    "timing_factors": ["short sentence"]
  },
  "recommendations": {
    "improvements": ["short sentence"],
    "target_audiences": ["short sentence"],
    "best_platforms": ["youtube"],
    "timing_advice": ["short sentence"]
  },
  "best_publish_window": {"best_days": ["Tuesday"], "best_hours": "18:00-21:00 local"},
  "comparable_examples": [{"title": "example", "score": 0.7, "similarity": 0.6}]
}
"""


def _unit(value: Any, default: float = 0.5) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number > 1:
        number = number / 100.0
    return round(min(max(number, 0.0), 0.99), 4)


def _sentences(value: Any, limit: int = 4) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    lines: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            lines.append(text[:240])
        if len(lines) >= limit:
            break
    return lines


def _extract_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Qwen score was not an object")
    return parsed


def parse_qwen_score(raw: str) -> dict[str, Any]:
    """Turn Qwen's JSON into the score document the studio already renders."""
    parsed = _extract_json(raw)
    scores = {key: _unit(parsed.get(key)) for key in SCORE_KEYS}
    if "overall_viability" not in parsed:
        scores["overall_viability"] = round(
            scores["trend_alignment"] * 0.15
            + scores["virality_probability"] * 0.20
            + scores["audience_fit"] * 0.20
            + scores["novelty"] * 0.15
            + scores["competitiveness"] * 0.10
            + scores["launch_timing"] * 0.10
            + scores["trend_creation_probability"] * 0.10,
            4,
        )
    spread = 0.06
    explanations_raw = parsed.get("explanations") if isinstance(parsed.get("explanations"), dict) else {}
    recommendations_raw = parsed.get("recommendations") if isinstance(parsed.get("recommendations"), dict) else {}
    window = parsed.get("best_publish_window") if isinstance(parsed.get("best_publish_window"), dict) else {}
    days = window.get("best_days")
    if not isinstance(days, list) or not days:
        days = ["Tuesday", "Thursday"]
    examples_raw = parsed.get("comparable_examples")
    examples: list[dict[str, Any]] = []
    if isinstance(examples_raw, list):
        for item in examples_raw[:3]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            examples.append(
                {
                    "title": title[:120],
                    "score": _unit(item.get("score")),
                    "similarity": _unit(item.get("similarity")),
                }
            )
    return {
        "model_version": QWEN_MODEL,
        **scores,
        "confidence_lower": round(max(scores["overall_viability"] - spread, 0.0), 4),
        "confidence_upper": round(min(scores["overall_viability"] + spread, 1.0), 4),
        "explanations": {key: _sentences(explanations_raw.get(key)) for key in LIST_KEYS},
        "recommendations": {key: _sentences(recommendations_raw.get(key)) for key in REC_KEYS},
        "comparable_examples": examples,
        "best_publish_window": {
            "best_days": [str(day)[:40] for day in days[:4]],
            "best_hours": str(window.get("best_hours") or "12:00-18:00 local")[:80],
        },
        "best_platforms": {
            "rankings": [
                {"platform": name, "fit_score": _unit(0.5)}
                for name in _sentences(recommendations_raw.get("best_platforms"), limit=4)
            ]
        },
        "models_used": [QWEN_MODEL],
        "feature_importance": [],
    }


def _reply_text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        text = "\n".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("text")
        )
        if text.strip():
            return text.strip()
    reasoning = message.get("reasoning") or message.get("reasoning_content") or ""
    return reasoning.strip() if isinstance(reasoning, str) else ""


async def score_project(
    *,
    user: User,
    project: Any,
    uploads: list[Any],
    trends: list[Any],
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
) -> dict[str, Any]:
    if not uses_qwen_analysis(user):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This plan uses the in-house model.")
    api_key = settings.resolve_agent_api_key()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Qwen analysis needs GROQ_API_KEY on the API.",
        )
    try:
        await ensure_daily_quota(user, limit=_daily_limit_for(normalize_plan(user)))
    except HTTPException as exc:
        if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Today's Qwen analyses are used up on this plan. Try again tomorrow.",
            ) from exc
        raise

    trend_lines = [
        f"{getattr(item, 'topic', '')} ({getattr(item, 'signal_type', 'trend')}, velocity {getattr(item, 'velocity', 0)})"
        for item in trends[:8]
        if getattr(item, "topic", None)
    ]
    file_lines = [
        f"{getattr(item, 'original_filename', 'file')} [{getattr(item, 'content_type', 'file')}]"
        for item in uploads[:8]
    ]
    brief = "\n".join(
        [
            f"Project: {getattr(project, 'name', '')}",
            f"Description: {getattr(project, 'description', '') or '(none)'}",
            f"Platform: {getattr(project, 'target_platform', '') or '(none)'}",
            f"Audience: {getattr(project, 'target_audience', '') or '(none)'}",
            f"Hashtags: {getattr(project, 'hashtags', None) or []}",
            f"Genres: {getattr(project, 'genres', None) or []}",
            f"Moods: {getattr(project, 'moods', None) or []}",
            f"Language: {getattr(project, 'language', '') or 'en'}",
            f"Region: {getattr(project, 'region', '') or '(none)'}",
            f"Files: {file_lines or ['(no file uploaded)']}",
            f"Live trends: {trend_lines or ['(no live trends stored yet)']}",
        ]
    )
    user_content: str | list[dict[str, Any]] = brief
    model = settings.AGENT_VISION_MODEL or QWEN_MODEL
    if image_bytes:
        import base64

        encoded = base64.b64encode(image_bytes).decode("ascii")
        user_content = [
            {"type": "text", "text": brief},
            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{encoded}"}},
        ]
        model = settings.AGENT_VISION_MODEL or QWEN_MODEL
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 1400,
        "messages": [
            {"role": "system", "content": _INSTRUCTION},
            {"role": "user", "content": user_content},
        ],
    }
    response = await _post_chat(api_key, payload)
    if response.status_code >= 400:
        raise _map_groq_response(response.status_code, response.text)
    data = response.json()
    choices = data.get("choices") or []
    message = (choices[0] or {}).get("message") if choices else None
    text = _reply_text(message) if isinstance(message, dict) else ""
    try:
        score = parse_qwen_score(text)
    except (ValueError, json.JSONDecodeError) as exc:
        logger.warning("Qwen score JSON was unusable")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Qwen could not finish this analysis. Try again in a moment.",
        ) from exc
    score["model_version"] = model
    score["models_used"] = [model]
    await bump_daily_quota(user)
    return score
