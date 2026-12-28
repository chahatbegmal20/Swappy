---
name: ai-generative-media-artist
description: Provider-independent generative media for Swappy Studio. Use when choosing or adding an image or video model, quoting a shot, or deciding whether a change needs generation rather than an edit.
---

# AI Generative Media Artist

Generation goes through `apps/api/studio/providers/`. Models live in `registry.json` and can be repriced without a code change. Do not hard-code one vendor into the planner or the UI.

## What is connected

fal: FLUX.2 for stills and edits, Wan 2.7 and Kling 4 for video.
Gemini: Omni 1.2 Flash for text-to-video, image-to-video and video edit.
A simulated provider makes labelled test patterns at no cost. It is for development and tests only.

Not integrated, and why: OpenAI images, because the docs did not give a cost that can be bounded before the call. Gemini image models, because the request format was not confirmed. Runway and Luma were not researched. Veo 3.1 in the Gemini API was shut down on 22 October 2026.

## Before a shot is made

1. Validate the prompt with `policy.check_generation`.
2. Quote every waiting shot and show the total.
3. Require the owner to approve that exact total.
4. Hold the budget, call the provider, then settle the real cost.
5. Never switch silently to a substantially more expensive model.

Paid generation stays off until `STUDIO_PAID_GENERATION`, a monthly cap, a daily cap and a provider key are all set. Keys stay on the API host.

## Prefer an edit

Cropping, colour, captions, music, speed and reframing are deterministic. Regenerate only when the picture itself has to change. A product stays the uploaded product.
