"""Text and caption layer, written as an ASS subtitle file for libass."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from apps.api.studio.schemas import Timeline, Word

FONTS_DIR = Path(__file__).parent / "fonts"

WHITE = "&H00FFFFFF"
INK = "&H00141010"
CHAMPAGNE = "&H007FC8F0"


@dataclass
class Line:
    start: float
    end: float
    words: list[Word]


def escape(text: str) -> str:
    """User text can't open an ASS override block or a control sequence."""
    clean = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    clean = "".join(ch for ch in clean if ch == "\n" or ord(ch) >= 32)
    return clean.strip().replace("\n", "\\N")


def _stamp(seconds: float) -> str:
    centis = max(0, round(seconds * 100))
    h, rest = divmod(centis, 360000)
    m, rest = divmod(rest, 6000)
    s, c = divmod(rest, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def caption_lines(words: list[Word], max_chars: int = 22, max_words: int = 4, gap: float = 0.6) -> list[Line]:
    """Group words into short readable lines, breaking at pauses and sentence ends."""
    lines: list[Line] = []
    current: list[Word] = []
    for word in words:
        if current:
            length = sum(len(w.text) + 1 for w in current) + len(word.text)
            ended = current[-1].text.rstrip()[-1:] in {".", "?", "!"}
            if length > max_chars or len(current) >= max_words or word.start - current[-1].end > gap or ended:
                lines.append(Line(current[0].start, current[-1].end, current))
                current = []
        current.append(word)
    if current:
        lines.append(Line(current[0].start, current[-1].end, current))
    for line, following in zip(lines, lines[1:]):
        line.end = min(max(line.end + 0.15, line.start + 0.4), following.start)
    return [line for line in lines if line.end > line.start]


def build_ass(
    timeline: Timeline,
    size: tuple[int, int],
    scene_starts: dict[str, float],
    scene_ends: dict[str, float],
    words: list[Word],
) -> str:
    """Return the ASS document, or an empty string when there is no text to draw."""
    width, height = size
    unit = min(width, height) / 1080
    tall = height > width * 1.3
    side = round(width * 0.08)

    def px(value: float) -> int:
        return max(1, round(value * unit))

    # Bottom margin clears the caption and button area apps draw over vertical video.
    caption_v = round(height * (0.21 if tall else 0.08))
    caption_size = px(82 if tall else 62)
    styles = {
        # name: font, size, colour, outline colour, bold, border style, outline, shadow, align, margin V
        "hook": ("Anton", px(132 if tall else 116), WHITE, INK, 0, 1, px(5), px(3), 8, round(height * (0.15 if tall else 0.10))),
        "title": ("DM Serif Display", px(104), WHITE, INK, 0, 1, px(1), px(3), 5, 0),
        "lower_third": ("Poppins SemiBold", px(48), WHITE, INK, 0, 1, px(2), px(2), 1, round(height * (0.33 if tall else 0.18))),
        "cta": ("Poppins", px(62), INK, CHAMPAGNE, -1, 3, px(18), 0, 5, 0),
        "label": ("Poppins SemiBold", px(36), WHITE, INK, 0, 1, px(2), px(1), 7, round(height * 0.05)),
        "cap_clean": ("Poppins SemiBold", caption_size - px(10), WHITE, INK, 0, 1, px(3), px(2), 2, caption_v),
        "cap_bold": ("Anton", caption_size + px(8), WHITE, INK, 0, 1, px(6), px(2), 2, caption_v),
        "cap_highlight": ("Poppins", caption_size, WHITE, INK, -1, 1, px(5), px(2), 2, caption_v),
    }
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
    ]
    for name, (font, points, colour, edge, bold, border, outline, shadow, align, margin) in styles.items():
        head.append(
            f"Style: {name},{font},{points},{colour},{colour},{edge},&H80000000,{bold},0,0,0,100,100,0,0,"
            f"{border},{outline},{shadow},{align},{side},{side},{margin},1"
        )
    head += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    events: list[str] = []

    def add(layer: int, start: float, end: float, style: str, body: str) -> None:
        if end - start >= 0.03:
            events.append(f"Dialogue: {layer},{_stamp(start)},{_stamp(end)},{style},,0,0,0,,{body}")

    motion = {
        "hook": "{\\fad(60,120)\\fscx86\\fscy86\\t(0,140,\\fscx100\\fscy100)}",
        "title": "{\\fad(350,350)}",
        "lower_third": "{\\fad(200,200)}",
        "cta": "{\\fad(120,120)\\fscx92\\fscy92\\t(0,160,\\fscx100\\fscy100)}",
        "label": "{\\fad(150,150)}",
    }
    for item in timeline.text:
        start = scene_starts[item.scene_id] + item.offset
        end = min(start + item.duration, scene_ends[item.scene_id])
        body = escape(item.text)
        if item.style == "hook":
            body = body.upper()
        place = ""
        if item.x is not None and item.y is not None:
            place = f"{{\\an5\\pos({round(item.x * width)},{round(item.y * height)})}}"
        if timeline.output != "video":
            add(1, 0, 10, item.style, place + body)
        elif body:
            add(1, start, end, item.style, place + motion[item.style] + body)

    if timeline.captions.enabled and timeline.output == "video":
        style = timeline.captions.style
        for line in caption_lines(words):
            texts = [escape(w.text) for w in line.words]
            if style == "highlight":
                for i, word in enumerate(line.words):
                    begin = line.start if i == 0 else word.start
                    finish = line.words[i + 1].start if i + 1 < len(line.words) else line.end
                    body = " ".join(
                        f"{{\\1c{CHAMPAGNE}&}}{t}{{\\1c{WHITE}&}}" if j == i else t for j, t in enumerate(texts)
                    )
                    add(0, begin, finish, "cap_highlight", body)
            elif style == "bold":
                add(0, line.start, line.end, "cap_bold", "{\\fscx92\\fscy92\\t(0,90,\\fscx100\\fscy100)}" + " ".join(texts).upper())
            else:
                add(0, line.start, line.end, "cap_clean", " ".join(texts))
    return "\n".join(head + events) + "\n" if events else ""


def to_srt(words: list[Word]) -> str:
    def stamp(seconds: float) -> str:
        ms = max(0, round(seconds * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    blocks = [
        f"{i}\n{stamp(line.start)} --> {stamp(line.end)}\n{' '.join(w.text for w in line.words)}\n"
        for i, line in enumerate(caption_lines(words, max_chars=42, max_words=9), 1)
    ]
    return "\n".join(blocks)
