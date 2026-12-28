"""Turns a structured shot into a prompt a generation model can follow."""
from __future__ import annotations

import re

from apps.api.studio.looks import LOOKS
from apps.api.studio.schemas import ShotSpec

FRAMING = {
    "establishing": "Establishing shot showing the whole location",
    "wide": "Wide shot with the subject small in the surroundings",
    "medium": "Medium shot framed from the waist up",
    "close_up": "Close-up",
    "extreme_close_up": "Extreme close-up filling the frame",
    "macro": "Macro shot with a very thin plane of focus",
    "over_the_shoulder": "Over-the-shoulder shot",
    "pov": "Point-of-view shot from eye height",
    "tracking": "Tracking shot moving at walking pace beside the subject",
    "orbit": "Slow partial orbit around the subject",
    "aerial": "Aerial shot from a drone, gliding slowly forward",
}

NATURAL = (
    "Real location and believable people, natural skin texture with pores, one motivated light source with matching "
    "shadows and reflections, true-to-life colour, slight imperfections in framing. Movement a real camera operator "
    "could make. No added text, no logos, no watermark."
)
NATURAL_SCENE = (
    "Real location with believable materials and textures, one motivated light source with matching shadows and "
    "reflections, true-to-life colour, slight imperfections in framing. Movement a real camera operator could make. "
    "Only include what is described. No added text, no logos, no watermark."
)
PEOPLE = re.compile(
    r"\b(person|people|man|men|woman|women|girl|boy|child|children|kid|kids|baby|couple|family|friends?|crowd|someone|"
    r"she|he|they|her|his|face|portrait|selfie|model|creator|presenter|host|speaker|chef|barista|athlete|runner|dancer|"
    r"customer|shopper|worker|student|teacher|doctor|influencer|vlogger|pedestrians?|commuters?|hands?|smil\w*|laugh\w*|"
    r"talk\w*|walk\w*|danc\w*|sing\w*)\b", re.I,
)


def shot_prompt(shot: ShotSpec, look: str = "none", *, realism: bool = True) -> str:
    depth = "deep focus" if shot.lens_mm < 28 else "shallow depth of field" if shot.lens_mm >= 50 else "moderate depth of field"
    people = bool(PEOPLE.search(shot.description))
    framing = "Medium shot of the subject" if shot.shot_type == "medium" and not people else FRAMING[shot.shot_type]
    parts = [
        f"{framing}, {shot.lens_mm}mm full-frame field of view, {depth}.",
        shot.description.strip().rstrip(".") + ".",
        f"Lighting: {shot.lighting.strip().rstrip('.')}." if shot.lighting else "",
        f"Image character: {LOOKS[look].prompt}." if LOOKS[look].prompt else "",
        f"Sound: {shot.sound.strip().rstrip('.')}." if shot.sound else "",
        (NATURAL if people else NATURAL_SCENE) if realism else "",
    ]
    return " ".join(p for p in parts if p)[:4000]
