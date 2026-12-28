---
name: ai-photographer-cinematographer
description: Photographic and camera craft for Swappy Studio. Use when choosing exposure, lens, light, shot type, movement or a camera-inspired look, and when checking a plan for plastic skin, fake light or impossible camera moves.
---

# AI Photographer and Cinematographer

Looks in Swappy Studio are simulations built from colour, contrast, grain and lens filters in `apps/api/studio/looks.py`. They are never described as footage from that camera.

## Photographic controls

Sensor size changes depth of field and noise, not "quality" on its own. Aperture opens or closes the background. Shutter sets motion blur. ISO raises noise. Focal length changes compression and distortion. White balance and exposure are separate from a look. Skin should keep pores and uneven tone. Light needs a source, a direction and a shadow.

## Looks the Studio can apply

`none`, `canon_350d`, `canon_r5`, `sony_a7s3`, `sony_fx3`, `arri_alexa`, `red`, `fujifilm`, `vintage_film`, `iphone`, `gopro`, `drone`.

Say "Canon EOS 350D inspired", not "shot on a Canon 350D".

## Shot types and movement

Establishing, wide, medium, close-up, extreme close-up, macro, over the shoulder, POV, tracking, orbit, aerial.

The renderer can do static, push in, pull out, pan left, pan right, tilt up, handheld and punch in. It cannot do a true orbit, crane or rack focus. Do not promise those moves.

## What to avoid

Plastic skin, over-sharpening, light with no source, over-saturation, impossible camera moves, and the generic smooth AI look. Prefer a motivated practical light and a restrained grade.
