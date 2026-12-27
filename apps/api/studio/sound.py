"""Sound made from scratch with FFmpeg, so there is nothing to license.

These are simple synthesised beds and effects. They are not a substitute for a
composed track, and the interface says so.
"""
from __future__ import annotations

# name: (natural length in seconds or None for "any length", label)
SOUNDS: dict[str, tuple[float | None, str]] = {
    "whoosh": (0.6, "Whoosh"),
    "impact": (1.4, "Impact"),
    "riser": (2.0, "Riser"),
    "city_night": (None, "City at night"),
    "rain": (None, "Rain"),
    "cafe": (None, "Café murmur"),
    "room_tone": (None, "Room tone"),
    "bed_calm": (None, "Calm bed"),
    "bed_cinematic": (None, "Cinematic bed"),
    "bed_upbeat": (None, "Upbeat bed"),
}

RATE = 48000


def _chords(chords: list[tuple[float, ...]], hold: float) -> str:
    """A pad that swells on each chord. Level is zero at each change, so there are no clicks."""
    notes = []
    for voice in range(len(chords[0])):
        pick = f"{chords[-1][voice]}"
        for index in range(len(chords) - 2, -1, -1):
            pick = f"if(lt(mod(t,{hold * len(chords)}),{hold * (index + 1)}),{chords[index][voice]},{pick})"
        notes.append(f"(sin(2*PI*t*({pick}))+0.35*sin(4*PI*t*({pick})))")
    return f"0.09*pow(sin(PI*mod(t,{hold})/{hold}),0.5)*({'+'.join(notes)})"


MINOR = [(110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0), (98.0, 146.83, 196.0, 246.94), (82.41, 123.47, 164.81, 196.0)]
MAJOR = [(130.81, 196.0, 261.63, 329.63), (98.0, 146.83, 196.0, 246.94), (110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0)]


def recipe(name: str, seconds: float) -> tuple[list[str], str]:
    """Return (input arguments, audio filter) that produce the sound."""

    def noise(colour: str, amp: float, seed: int = 7) -> list[str]:
        return ["-f", "lavfi", "-i", f"anoisesrc=color={colour}:amplitude={amp}:seed={seed}:r={RATE}:d={seconds:.3f}"]

    def tone(expression: str) -> list[str]:
        return ["-f", "lavfi", "-i", f"aevalsrc=exprs='{expression}':s={RATE}:d={seconds:.3f}"]

    if name == "whoosh":
        return noise("pink", 0.9), "highpass=f=350,lowpass=f=5200,afade=t=in:d=0.32:curve=exp,afade=t=out:st=0.34:d=0.26:curve=exp"
    if name == "impact":
        return tone("0.9*exp(-4*t)*sin(2*PI*(38+60*exp(-18*t))*t)+0.25*exp(-40*t)*(random(0)*2-1)"), "lowpass=f=2400"
    if name == "riser":
        return noise("white", 0.6), "highpass=f=900,tremolo=f=9:d=0.35,afade=t=in:d=1.95:curve=cub,afade=t=out:st=1.95:d=0.05"
    if name == "city_night":
        return noise("brown", 0.8), "highpass=f=45,lowpass=f=900,tremolo=f=0.13:d=0.45,aecho=0.8:0.6:180|310:0.25|0.18"
    if name == "rain":
        return noise("white", 0.35), "highpass=f=700,lowpass=f=8500,tremolo=f=0.2:d=0.15"
    if name == "cafe":
        return noise("pink", 0.5), "bandpass=f=520:width_type=h:w=620,tremolo=f=2.7:d=0.4,tremolo=f=0.31:d=0.4,aecho=0.8:0.5:70|130:0.3|0.2"
    if name == "room_tone":
        return noise("brown", 0.12), "lowpass=f=500"
    if name == "bed_calm":
        return tone(_chords(MAJOR, 4)), "lowpass=f=1400,aecho=0.8:0.7:420|690:0.35|0.25"
    if name == "bed_cinematic":
        pulse = "+0.28*exp(-3*mod(t,2))*sin(2*PI*46*mod(t,2))"
        return tone(_chords(MINOR, 4) + pulse), "lowpass=f=1800,aecho=0.8:0.75:520|880:0.4|0.3"
    if name == "bed_upbeat":
        kick = "+0.42*exp(-14*mod(t,0.5))*sin(2*PI*(48+40*exp(-30*mod(t,0.5)))*mod(t,0.5))"
        hat = "+0.05*exp(-60*mod(t+0.25,0.5))*(random(0)*2-1)"
        return tone(_chords(MAJOR, 2) + kick + hat), "highpass=f=35"
    raise KeyError(name)
