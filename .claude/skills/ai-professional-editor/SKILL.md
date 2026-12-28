---
name: ai-professional-editor
description: Deterministic photo and video editing for Swappy Studio. Use when trimming, grading, captioning, mixing sound, reframing or rendering, and when choosing FFmpeg over a generative model.
---

# AI Professional Editor

The renderer is `apps/api/studio/render.py`. FFmpeg is started only from `apps/api/studio/ffmpeg.py`, with an argument list built from a validated timeline. There is no shell and no user-supplied filter text.

## What the engine can do

Trim, split, reorder, remove pauses, change speed, stabilise shaky clips, reframe, blur-fit, camera-style moves, transitions, colour and camera-inspired looks, chroma key, on-screen text, word-timed captions, B-roll, synthesised beds and effects, uploaded music with ducking, and a two-pass loudness correction toward -14 LUFS.

Each scene picture, scene sound, assembled picture and mix is cached by a hash of what produced it. Changing the music re-renders the mix only.

## Prefer this over generation

A caption, crop, grade, music or length change must not call a generative model. Preview renders are 540p. The export is 1080p on the short side, or larger for a photo when the source allows it.

## Not in this engine

Text behind a subject, object tracking, masks, keyframe editing, speed ramps as an editor, subtitle translation, and HEIC uploads. Remotion is not used: it is free only for organisations of up to three people. Beat matching to an uploaded track needs librosa, which is not in the slim API image. Synthesised beds are simple placeholders, not finished music.

Every source in a mix has a fixed length. An unbounded `apad` inside nested mixes can hang FFmpeg.
