"""Camera-inspired looks and colour grading.

A look is a simulation of a camera's general character, built from ordinary colour,
contrast, grain and lens filters. It is never presented as footage from that camera.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from apps.api.studio.schemas import GRADE_FIELDS, Grade


@dataclass(frozen=True)
class Look:
    label: str
    description: str
    filters: tuple[str, ...] = ()
    grade: dict[str, float] = field(default_factory=dict)
    halation: float = 0
    # Wording for generative models: how the image should have been made, not a claim.
    prompt: str = ""


LOOKS: dict[str, Look] = {
    "none": Look("No look", "Your footage as it is."),
    "canon_350d": Look(
        "Canon EOS 350D inspired",
        "2005 consumer DSLR: narrow dynamic range, warm skin, firm contrast, visible chroma noise.",
        (
            "curves=r='0/0 0.22/0.19 0.75/0.82 0.94/1':g='0/0 0.22/0.19 0.75/0.79 0.96/1':b='0/0.01 0.25/0.21 0.75/0.75 1/0.97'",
            "eq=saturation=1.08",
            "noise=c0s=5:c1s=9:c2s=9:c0f=t+u:c1f=t:c2f=t",
        ),
        {"sharpen": 0.15},
        prompt="early 2000s APS-C DSLR character, limited dynamic range with highlights close to clipping, "
        "warm natural skin with visible pores, slight chroma noise, kit-lens softness toward the corners",
    ),
    "canon_r5": Look(
        "Canon EOS R5 inspired",
        "Modern full-frame stills: clean, warm skin, gentle highlight roll-off.",
        ("curves=all='0/0 0.25/0.24 0.75/0.77 1/0.99'", "eq=saturation=1.05"),
        {"warmth": 0.06, "sharpen": 0.1},
        prompt="modern full-frame mirrorless character, clean files, natural warm skin, soft highlight roll-off",
    ),
    "sony_a7s3": Look(
        "Sony A7S III inspired",
        "Low-light mirrorless: open shadows, slightly cool, clean.",
        ("curves=all='0/0.015 0.25/0.27 0.75/0.75 1/0.98'", "eq=saturation=0.97"),
        {"warmth": -0.06},
        prompt="low-light full-frame mirrorless character, open shadows, neutral-cool balance, very low noise",
    ),
    "sony_fx3": Look(
        "Sony FX3 inspired",
        "Cinema-line: soft contrast, teal shadows and warm highlights.",
        (
            "curves=all='0/0.02 0.25/0.24 0.75/0.74 1/0.96'",
            "colorbalance=rs=-0.05:bs=0.06:rh=0.05:bh=-0.05",
            "eq=saturation=0.94",
        ),
        prompt="compact cinema camera character, soft contrast, restrained saturation, teal shadows, warm highlights",
    ),
    "arri_alexa": Look(
        "ARRI Alexa inspired",
        "Feature-film: long highlight roll-off, natural skin, soft texture.",
        ("curves=all='0/0.02 0.2/0.19 0.6/0.62 0.85/0.86 1/0.95'", "eq=saturation=0.92", "noise=alls=3:allf=t+u"),
        {"warmth": 0.04},
        halation=0.10,
        prompt="large-format digital cinema character, long highlight roll-off, natural skin tones, fine organic texture",
    ),
    "red": Look(
        "RED inspired",
        "High-detail cinema: crisp, dense contrast, rich colour.",
        ("curves=all='0/0 0.22/0.17 0.7/0.74 1/0.98'", "eq=saturation=1.06"),
        {"sharpen": 0.2},
        prompt="high-resolution digital cinema character, crisp detail, dense contrast, rich colour",
    ),
    "fujifilm": Look(
        "Fujifilm inspired",
        "Classic-chrome style: muted, firm midtones, cyan-leaning blues.",
        (
            "curves=all='0/0.02 0.25/0.21 0.75/0.77 1/0.97'",
            "colorbalance=rs=-0.03:gs=0.01:bs=0.03:rm=0.02:bm=-0.03",
            "eq=saturation=0.82",
            "noise=alls=5:allf=t+u",
        ),
        prompt="muted chrome-film colour, firm midtone contrast, restrained saturation, fine grain",
    ),
    "vintage_film": Look(
        "Vintage film inspired",
        "Lifted blacks, warm fade, grain and halation.",
        (
            "curves=r='0/0.07 0.5/0.54 1/0.97':g='0/0.05 0.5/0.50 1/0.94':b='0/0.08 0.5/0.46 1/0.85'",
            "eq=saturation=0.85",
            "noise=alls=13:allf=t+u",
            "vignette=angle=PI/6",
        ),
        halation=0.28,
        prompt="35mm colour negative character, lifted blacks, warm faded highlights, visible grain, red halation near lights",
    ),
    "iphone": Look(
        "iPhone inspired",
        "Phone processing: lifted shadows, bright, sharpened.",
        ("curves=all='0/0.02 0.25/0.30 0.75/0.79 1/1'", "eq=saturation=1.10"),
        {"sharpen": 0.35},
        prompt="authentic phone video character, deep focus, lifted shadows, casual handheld framing, no colour grade",
    ),
    "gopro": Look(
        "GoPro inspired",
        "Action camera: wide-angle bend, vivid, crisp.",
        ("lenscorrection=k1=0.10:k2=0.02:i=bilinear", "crop=iw*0.90:ih*0.90", "eq=saturation=1.22:contrast=1.06"),
        {"sharpen": 0.4},
        prompt="ultra-wide action camera character, barrel distortion, deep focus, vivid colour, body-mounted perspective",
    ),
    "drone": Look(
        "Drone inspired",
        "Aerial: clear, slightly cool, haze reduced.",
        ("curves=all='0/0 0.25/0.21 0.75/0.77 1/0.99'", "eq=saturation=1.08"),
        {"warmth": -0.04, "sharpen": 0.2},
        prompt="aerial drone character, small sensor, deep focus, smooth gliding movement, light atmospheric haze",
    ),
}


def combine(*grades: Grade) -> Grade:
    """Add grades together and keep every field inside its own limits."""
    values: dict[str, float] = {}
    for name in GRADE_FIELDS:
        total = sum(getattr(g, name) for g in grades)
        low = 0 if name in {"grain", "vignette", "sharpen"} else (-2 if name == "exposure" else -1)
        high = 2 if name == "exposure" else 1
        values[name] = round(min(high, max(low, total)), 4)
    return Grade(**values)


def grade_filters(g: Grade) -> list[str]:
    out: list[str] = []
    if g.exposure:
        out.append(f"exposure=exposure={g.exposure:.3f}")
    if g.warmth:
        # Below 6500 K is warmer. The filter keeps lightness so faces don't dim.
        w = g.warmth
        kelvin = 6500 - 5200 * w + 1900 * w * w if w > 0 else 6500 - 7000 * w + 5000 * w * w
        out.append(f"colortemperature=temperature={kelvin:.0f}:pl=0.6")
    if g.tint:
        out.append(f"colorbalance=gm={-0.25 * g.tint:.3f}:gs={-0.12 * g.tint:.3f}")
    if g.shadows or g.highlights:
        low = min(0.45, max(0.05, 0.25 + 0.14 * g.shadows))
        high = min(0.95, max(0.55, 0.75 + 0.14 * g.highlights))
        out.append(f"curves=all='0/0 0.25/{low:.3f} 0.75/{high:.3f} 1/1'")
    if g.contrast or g.saturation:
        out.append(f"eq=contrast={1 + 0.4 * g.contrast:.3f}:saturation={max(0, 1 + 0.8 * g.saturation):.3f}")
    if g.sharpen:
        out.append(f"unsharp=5:5:{0.9 * g.sharpen:.3f}:5:5:0")
    if g.vignette:
        out.append(f"vignette=angle={0.2 + 0.7 * g.vignette:.3f}")
    if g.grain:
        out.append(f"noise=alls={max(1, round(22 * g.grain))}:allf=t+u")
    return out


def colour_chain(look_id: str, grade: Grade, size: tuple[int, int]) -> str:
    """One filter chain for the look and the grade. May contain an internal split."""
    look = LOOKS[look_id]
    total = combine(Grade(**look.grade), grade)
    parts = grade_filters(total)[:]
    chain = [p for p in parts if not p.startswith(("noise", "vignette", "unsharp"))]
    finish = [p for p in parts if p.startswith(("noise", "vignette", "unsharp"))]
    look_filters = [f for f in look.filters if not f.startswith(("noise", "vignette"))]
    look_finish = [f for f in look.filters if f.startswith(("noise", "vignette"))]
    ordered = chain + look_filters
    if any("crop=" in f for f in look.filters):
        ordered.append(f"scale={size[0]}:{size[1]}")
    text = ",".join(ordered) or "null"
    if look.halation:
        blur = max(4, size[0] // 60)
        text += (
            ",format=gbrp,split[hb][hl];"
            f"[hl]curves=r='0/0 0.72/0 1/1':g='0/0 0.80/0 1/0.35':b='0/0 0.9/0 1/0.15',gblur=sigma={blur}[hg];"
            f"[hb][hg]blend=all_mode=screen:all_opacity={look.halation}"
        )
    tail = finish + look_finish
    return text + ("," + ",".join(tail) if tail else "")


def catalogue() -> list[dict[str, str]]:
    return [{"id": k, "label": v.label, "description": v.description} for k, v in LOOKS.items()]
