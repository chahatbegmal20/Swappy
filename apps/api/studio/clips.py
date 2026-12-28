"""Finds the moments of a long clip worth cutting out."""
from __future__ import annotations

import re

from apps.api.studio.patches import Material

STRONG = re.compile(r"\b(why|how|secret|never|always|best|worst|stop|mistake|actually|imagine|you|free|new)\b|\?|!|\d", re.I)


def suggest(m: Material, count: int = 3, length: float = 15) -> list[tuple[float, float]]:
    total = m.info.duration
    if m.info.kind != "video" or total < 2:
        return []
    length = min(length, max(1.0, total / max(1, count)))
    count = max(1, min(count, int(total // length) or 1))
    step = max(0.5, length / 4)
    quiet = sum(b - a for a, b in m.info.silences)
    candidates: list[tuple[float, float]] = []
    at = 0.0
    while at + length <= total + 0.01:
        end = at + length
        words = [w for w in m.words if at <= w.start < end]
        score = len(words) + 2 * sum(1 for w in words if STRONG.search(w.text))
        if m.info.has_audio and quiet < total * 0.95:
            score -= sum(max(0, min(b, end) - max(a, at)) for a, b in m.info.silences) * 2
        score += 0.5 * sum(1 for c in m.info.cuts if at < c < end)
        candidates.append((score, at))
        at += step
    chosen: list[tuple[float, float]] = []
    # Prefer spread-out moments when scores tie.
    for _, start in sorted(candidates, key=lambda c: (-c[0], c[1])):
        if all(start >= b or start + length <= a for a, b in chosen):
            chosen.append((round(start, 2), round(min(total, start + length), 2)))
        if len(chosen) == count:
            break
    return sorted(chosen)
