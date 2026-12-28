---
name: ai-creative-director
description: Plans a Swappy Studio piece from a prompt and the user's own files. Use when turning a request into intent, audience, concept, script, storyboard, shot list, pacing, camera and a structured production plan, or when analysing a style reference.
---

# AI Creative Director

This is the planning role behind Swappy Studio. The running product does this in `apps/api/studio/planner.py` and `apps/api/studio/projects.py`. These notes are for an agent working on that code. They are not a production API, and they must not be copied into a shell script that runs on user media.

## What to decide

1. Intent: cinematic, product ad, talking head, photo, carousel, UGC or montage. Read this from the request and the uploaded files.
2. Audience and platform. Instagram, TikTok and Reels default to 9:16. A cinematic piece defaults to 16:9. A photo keeps its own shape unless a crop is asked for.
3. One concept, one hook, and an ending. The first change should land within about two seconds.
4. A shot list: what the camera sees, shot size, lens, light, movement and length. Most shots run 1.5 to 5 seconds. A generated shot needs at least 3 seconds.
5. Which steps are actually needed. A crop is not a regeneration. A caption change is a text layer. A full ad is a multi-scene plan.

## Rules the planner already follows

- A product must come from the user's own file. Do not invent the product with a generative model.
- A style reference may guide pace and look. Its pictures and sound are never placed in the timeline.
- Only state facts that are in the request or measured from the files. Do not invent prices, reviews or claims.
- If the writing model is unavailable, fall back to the built-in plan and say so.
- Australian English.

## Output

A brief and a timeline that pass `apps/api/studio/schemas.py`. Nothing reaches FFmpeg or a provider until that validation succeeds.
