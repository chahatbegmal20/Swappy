---
name: ai-quality-virality-director
description: Checks a Swappy Studio render and reports what was measured. Use when reviewing photorealism, continuity, captions, loudness, pacing or platform fit. Never invent a virality score.
---

# AI Realism, Quality and Virality Director

The report is built in `apps/api/studio/quality.py`. Every check has a basis:

- `measured`: taken from the file with FFmpeg, such as size, length, black frames, freeze, flicker, loudness and peak.
- `guideline`: a common platform rule of thumb, such as a change in the first three seconds or caption reading speed.
- `model_opinion`: a model's judgement. The Studio does not currently add these.

## Virality

Do not show a virality score and do not promise that a piece will go viral.

The repository's XGBoost classifier was cross-validated on its 2,000-row dataset and scored at chance (mean AUC about 0.49). `services/scoring_engine.py` on the slim API derives scores from a hash of the project id, and `services/ml_inference/scorer.py` trains on random synthetic data. Those scores are not evidence. The Studio report says so in `prediction_note`.

## Selective repair

A failed or warning check may carry one structured edit. Apply only that edit, re-render, and stop. Retries are bounded. Do not regenerate a shot to fix a caption or a loudness problem.
