"""Paid plans parse a Qwen score. Silver stays off that path."""
import json

from apps.api.services.qwen_scoring import parse_qwen_score
from apps.api.services.subscription_service import uses_qwen_analysis


class _User:
    def __init__(self, plan: str):
        self.subscription_plan = plan


def test_paid_plans_use_qwen_and_silver_does_not():
    assert uses_qwen_analysis(_User("platinum"))
    assert uses_qwen_analysis(_User("radiant"))
    assert uses_qwen_analysis(_User("studio"))
    assert uses_qwen_analysis(_User("house"))
    assert not uses_qwen_analysis(_User("silver"))
    assert not uses_qwen_analysis(_User("free"))


def test_parse_qwen_score_clamps_percentages_and_keeps_the_shape():
    raw = """Here is the score:
```json
{
  "trend_alignment": 82,
  "virality_probability": 0.7,
  "audience_fit": 0.66,
  "novelty": 0.4,
  "competitiveness": 0.55,
  "launch_timing": 0.61,
  "trend_creation_probability": 0.33,
  "overall_viability": 0.64,
  "explanations": {
    "trend_factors": ["Sits near a live audio trend"],
    "audience_factors": "Creators aged 18-24",
    "content_factors": [],
    "timing_factors": ["Thursday evening is open"]
  },
  "recommendations": {
    "improvements": ["Open on the chorus"],
    "target_audiences": ["Gen Z"],
    "best_platforms": ["tiktok", "youtube"],
    "timing_advice": ["Publish Thursday 6pm"]
  },
  "best_publish_window": {"best_days": ["Thursday"], "best_hours": "18:00-21:00"},
  "comparable_examples": [{"title": "Studio diary", "score": 71, "similarity": 0.6}]
}
```"""
    score = parse_qwen_score(raw)
    assert score["trend_alignment"] == 0.82
    assert score["overall_viability"] == 0.64
    assert score["explanations"]["audience_factors"] == ["Creators aged 18-24"]
    assert score["recommendations"]["best_platforms"] == ["tiktok", "youtube"]
    assert score["comparable_examples"][0]["score"] == 0.71
    assert score["best_publish_window"]["best_days"] == ["Thursday"]
    assert score["models_used"]
    json.dumps(score)
