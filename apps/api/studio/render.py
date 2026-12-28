"""Incremental renderer.

Every intermediate is stored under a hash of exactly what produced it: one file per
scene picture, one per scene sound, one for the assembled picture and one for the mix.
Changing the music therefore re-renders the mix only, and changing one scene
re-renders that scene only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal, Optional

from apps.api.studio import ffmpeg, sound, text
from apps.api.studio.config import studio_settings
from apps.api.studio.ffmpeg import MediaError
from apps.api.studio.looks import colour_chain, combine
from apps.api.studio.schemas import AudioItem, MediaInfo, Motion, Scene, Timeline, Word

ENGINE_VERSION = 2
RATE = sound.RATE
XFADE = {
    "dissolve": "fade", "fade_black": "fadeblack", "fade_white": "fadewhite", "slide_left": "slideleft",
    "slide_up": "slideup", "wipe": "wipeleft", "zoom": "zoomin",
}
Quality = Literal["preview", "final"]


@dataclass
class Source:
    path: Path
    sha256: str
    info: MediaInfo
    words: list[Word] = field(default_factory=list)
    generated: bool = False
    simulated: bool = False


@dataclass
class Placed:
    scene: Scene
    start: int  # frames
    frames: int
    overlap: int  # frames shared with the next scene


@dataclass
class RenderResult:
    path: Path
    extra: list[Path] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)


def lay_out(timeline: Timeline) -> list[Placed]:
    """Where each scene sits, in whole frames, once transitions overlap."""
    frames = [max(2, round(s.duration * timeline.fps)) for s in timeline.scenes]
    placed: list[Placed] = []
    cursor = 0
    for i, scene in enumerate(timeline.scenes):
        overlap = 0
        if i + 1 < len(timeline.scenes) and scene.transition_out.type != "cut":
            overlap = min(round(scene.transition_out.duration * timeline.fps), frames[i] // 3, frames[i + 1] // 3)
        placed.append(Placed(scene, cursor, frames[i], overlap))
        cursor += frames[i] - overlap
    return placed


def total_seconds(timeline: Timeline) -> float:
    placed = lay_out(timeline)
    return (placed[-1].start + placed[-1].frames) / timeline.fps if placed else 0.0


def timeline_words(timeline: Timeline, sources: dict[str, Source]) -> list[Word]:
    """Speech in timeline time. Captions follow the cut because they are derived from it."""
    out: list[Word] = []
    for item in lay_out(timeline):
        scene = item.scene
        source = sources.get(scene.asset_id or "")
        if not source or scene.audio.mute:
            continue
        start = item.start / timeline.fps
        source_end = scene.source_in + scene.source_duration
        for word in source.words:
            middle = (word.start + word.end) / 2
            if scene.source_in <= middle < source_end:
                begin = start + max(0.0, word.start - scene.source_in) / scene.speed
                finish = start + min(scene.source_duration, word.end - scene.source_in) / scene.speed
                out.append(Word(text=word.text, start=round(begin, 3), end=round(max(finish, begin + 0.05), 3)))
    spoken = [a for a in timeline.audio if a.role == "voiceover" and a.asset_id in sources and sources[a.asset_id].words]
    if spoken:
        end = total_seconds(timeline)
        for item in spoken:
            for word in sources[item.asset_id].words:
                begin = item.start + word.start - item.source_in
                if item.start <= begin < end:
                    out.append(Word(text=word.text, start=round(begin, 3), end=round(min(end, begin + max(0.05, word.end - word.start)), 3)))
        out.sort(key=lambda w: w.start)
    return out


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def _digest(spec: object) -> str:
    raw = json.dumps(spec, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{ENGINE_VERSION}:{raw}".encode()).hexdigest()[:40]


def trim_cache() -> None:
    """Drop the least recently used intermediates once the cache is over its limit."""
    files = [(f.stat().st_atime, f.stat().st_size, f) for f in studio_settings.cache_dir.iterdir() if f.is_file()]
    total = sum(size for _, size, _ in files)
    limit = studio_settings.STUDIO_CACHE_MAX_MB * 1024 * 1024
    for _, size, file in sorted(files, key=lambda f: f[0]):
        if total <= limit:
            break
        file.unlink(missing_ok=True)
        total -= size


class Renderer:
    def __init__(
        self,
        timeline: Timeline,
        sources: dict[str, Source],
        quality: Quality = "preview",
        cancel: Optional[threading.Event] = None,
        on_progress: Optional[Callable[[float, str], None]] = None,
    ):
        self.timeline = timeline
        self.sources = sources
        self.quality = quality
        self.cancel = cancel or threading.Event()
        self.on_progress = on_progress or (lambda fraction, stage: None)
        self.fps = timeline.fps
        self.size = self._output_size()
        self.result = RenderResult(path=Path())
        self.done = 0
        self.steps = 1
        self.tmp = Path()

    # -- shared helpers -----------------------------------------------------

    def _output_size(self) -> tuple[int, int]:
        width, height = self.timeline.size
        photo = self.timeline.output != "video"
        first = next((self.sources[s.asset_id].info for s in self.timeline.scenes if s.asset_id in self.sources), None)
        if self.timeline.aspect == "original" and first and first.width:
            scale = min(1.0, 4096 / max(first.width, first.height))
            width, height = first.width * scale, first.height * scale
        elif photo and self.quality == "final" and first and min(first.width, first.height) >= 1600:
            width, height = width * 2, height * 2
        if self.quality == "preview":
            scale = min(1.0, (960 if photo else 540) / min(width, height))
            width, height = width * scale, height * scale
        return _even(width), _even(height)

    def _source(self, asset_id: str | None, what: str) -> Source:
        source = self.sources.get(asset_id or "")
        if not source:
            raise MediaError(f"{what} has no media yet. Upload a clip or generate it first.")
        return source

    def _make(self, label: str, spec: object, suffix: str, build: Callable[[Path], None]) -> Path:
        """Return the cached file for `spec`, building it if it doesn't exist."""
        target = studio_settings.cache_dir / f"{_digest(spec)}{suffix}"
        if target.exists() and target.stat().st_size > 0:
            os.utime(target)
            self.result.reused.append(label)
        else:
            partial = self.tmp / f"{target.stem}.part{suffix}"
            build(partial)
            # Rename is atomic, so a crash never leaves a half-written file in the cache.
            os.replace(partial, target)
            self.result.rendered.append(label)
        self.done += 1
        self.on_progress(min(0.99, self.done / self.steps), label)
        return target

    def _run(self, args: list[str], label: str = "", seconds: float = 0) -> str:
        def tick(at: float) -> None:
            if seconds:
                self.on_progress(min(0.99, (self.done + min(1, at / seconds)) / self.steps), label)

        return ffmpeg.run([*args], cwd=self.tmp, cancel=self.cancel, on_seconds=tick)

    def _encode(self, crf_preview: int, crf_final: int) -> list[str]:
        final = self.quality == "final"
        return [
            *ffmpeg.threads(), "-c:v", "libx264", "-preset", "veryfast" if not final else "fast",
            "-crf", str(crf_final if final else crf_preview), "-pix_fmt", "yuv420p", "-r", str(self.fps),
            "-g", str(self.fps * 2), "-video_track_timescale", "90000",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        ]

    # -- picture ------------------------------------------------------------

    def _geometry(self, scene: Scene, width: int, height: int) -> str:
        fx, fy = scene.motion.focus_x, scene.motion.focus_y
        cover = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={width}:{height}:(iw-ow)*{fx:.3f}:(ih-oh)*{fy:.3f}"
        )
        if scene.fit == "cover":
            return cover
        return (
            "split[ga][gb];"
            f"[ga]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,crop={width // 4}:{height // 4},"
            f"gblur=sigma={max(6, width // 60)},eq=brightness=-0.08:saturation=0.8,scale={width}:{height}[gc];"
            f"[gb]scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos[gd];"
            "[gc][gd]overlay=(W-w)/2:(H-h)/2"
        )

    def _motion(self, motion: Motion, frames: int) -> str:
        width, height = self.size
        amount = 0.04 + 0.2 * motion.strength
        p = f"min(1,in/{frames})"
        ease = f"({p}*{p}*(3-2*{p}))"
        zoom = {
            "push_in": f"1+{amount:.4f}*{ease}",
            "pull_out": f"1+{amount:.4f}*(1-{ease})",
            "punch_in": f"{1.06 + 0.2 * motion.strength:.4f}",
            "handheld": f"{1.03 + 0.05 * motion.strength:.4f}",
        }.get(motion.preset, f"{1 + amount:.4f}")
        x, y = f"(iw-iw/zoom)*{motion.focus_x:.3f}", f"(ih-ih/zoom)*{motion.focus_y:.3f}"
        t = f"(in/{self.fps})"
        if motion.preset == "pan_left":
            x = f"(iw-iw/zoom)*(1-{ease})"
        elif motion.preset == "pan_right":
            x = f"(iw-iw/zoom)*{ease}"
        elif motion.preset == "tilt_up":
            y = f"(ih-ih/zoom)*(1-{ease})"
        elif motion.preset == "handheld":
            x = f"(iw-iw/zoom)*(0.5+0.24*sin({t}*1.9)+0.14*sin({t}*4.3+1))"
            y = f"(ih-ih/zoom)*(0.5+0.22*sin({t}*1.5+2)+0.13*sin({t}*5.1))"
        return f"zoompan=z='{zoom}':x='{x}':y='{y}':d=1:s={width}x{height}:fps={self.fps}"

    def _stabiliser(self, scene: Scene, source: Source) -> str:
        """First pass of two: measure the shake. Returns the second-pass filter."""
        data = f"{_digest([source.sha256, scene.source_in, scene.source_duration])}.trf"
        self._run([
            "-ss", f"{scene.source_in:.3f}", "-t", f"{scene.source_duration:.3f}", *ffmpeg.input_args(source.path),
            "-an", "-vf", f"vidstabdetect=shakiness=6:accuracy=12:result={data}", "-f", "null", "-",
        ])
        return f"vidstabtransform=input={data}:smoothing=18:optzoom=1:interpol=bicubic"

    def _picture_args(self, scene: Scene, frames: int) -> tuple[list[str], str]:
        """Inputs and filter graph for one scene. The graph's output is labelled [v]."""
        source = self._source(scene.asset_id, scene.title)
        if source.info.kind == "audio":
            raise MediaError(f"{scene.title} uses a sound file as its picture.")
        width, height = self.size
        moving = scene.motion.preset != "static" and self.timeline.output == "video"
        # Zooming from a larger frame hides the whole-pixel steps zoompan makes.
        over = (2.0 if self.quality == "preview" else 1.5) if moving else 1.0
        big = (_even(width * over), _even(height * over))
        still = source.info.kind == "image"
        chain: list[str] = []
        inputs: list[str] = []
        if still:
            inputs += ffmpeg.input_args(source.path)
            if source.path.suffix in {".png", ".webp"}:
                chain.append("format=rgba,split[pa][pb];[pb]drawbox=c=0xF3F1EE:t=fill:replace=1[pc];[pc][pa]overlay=format=auto")
        else:
            inputs += ["-ss", f"{scene.source_in:.3f}", "-t", f"{scene.source_duration + 0.5:.3f}", *ffmpeg.input_args(source.path)]
            if source.info.hdr:
                chain.append(
                    "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
                )
            if scene.stabilise:
                chain.append(self._stabiliser(scene, source))
            chain.append(f"setpts=(PTS-STARTPTS)/{scene.speed:.4f},fps={self.fps}")
        chain.append(self._geometry(scene, *big))
        graph = "[0:v]" + ",".join(chain)
        if scene.chroma_key:
            key = scene.chroma_key
            spill = "blue" if int(key.color[5:7], 16) > int(key.color[3:5], 16) else "green"
            if key.background_asset_id:
                back = self._source(key.background_asset_id, "The new background")
                inputs += (["-loop", "1"] if back.info.kind == "image" else ["-stream_loop", "-1"]) + ["-t", f"{scene.duration + 1:.3f}"] + ffmpeg.input_args(back.path)
                plate = f"[1:v]fps={self.fps},scale={big[0]}:{big[1]}:force_original_aspect_ratio=increase,crop={big[0]}:{big[1]}[plate]"
            else:
                plate = f"color=c=0x{key.background_color[1:]}:s={big[0]}x{big[1]}:r={self.fps}:d={scene.duration + 1:.3f}[plate]"
            graph += (
                f",chromakey=0x{key.color[1:]}:{key.similarity:.3f}:0.06,despill=type={spill}[keyed];"
                f"{plate};[plate][keyed]overlay=shortest=1"
            )
        if still and self.timeline.output == "video":
            graph += f",loop=loop={frames}:size=1:start=0,setpts=N/{self.fps}/TB"
        if moving:
            graph += "," + self._motion(scene.motion, frames)
        look = scene.look or self.timeline.look
        graph += "," + colour_chain(look, combine(self.timeline.grade, scene.grade), self.size)
        if self.timeline.output == "video":
            graph += f",tpad=stop_mode=clone:stop_duration={frames / self.fps + 1:.2f}"
        graph += ",scale=out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p[v]"
        return inputs, graph

    def _picture_spec(self, scene: Scene, frames: int) -> dict:
        source = self._source(scene.asset_id, scene.title)
        key = scene.chroma_key
        return {
            "sha": source.sha256, "in": scene.source_in, "speed": scene.speed, "frames": frames, "fit": scene.fit,
            "motion": scene.motion.model_dump(), "look": scene.look or self.timeline.look,
            "grade": combine(self.timeline.grade, scene.grade).model_dump(), "stab": scene.stabilise,
            "key": key.model_dump() if key else None,
            "plate": self.sources[key.background_asset_id].sha256 if key and key.background_asset_id in self.sources else None,
            "size": self.size, "fps": self.fps, "q": self.quality,
        }

    def _scene_picture(self, scene: Scene, frames: int, label: str) -> Path:
        def build(out: Path) -> None:
            inputs, graph = self._picture_args(scene, frames)
            self._run(
                [*inputs, "-filter_complex", graph, "-map", "[v]", "-an", "-frames:v", str(frames), *self._encode(23, 15), str(out)],
                label, frames / self.fps,
            )

        return self._make(label, self._picture_spec(scene, frames), ".mp4", build)

    def _join(self, files: list[Path], out: Path) -> None:
        listing = self.tmp / f"{out.stem}.txt"
        # Paths are ours (cache hashes), never user-supplied names.
        listing.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
        self._run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out)])

    def _picture(self, placed: list[Placed], subtitles: str) -> Path:
        pictures = [self._scene_picture(p.scene, p.frames, f"Scene {i}") for i, p in enumerate(placed, 1)]
        cutaways = []
        for i, cut in enumerate(self.timeline.cutaways, 1):
            info = self._source(cut.asset_id, "B-roll").info
            wide = info.width / max(1, info.height) > 1.6 * self.size[0] / self.size[1]
            stand_in = Scene(
                title=f"B-roll {i}", asset_id=cut.asset_id, source_in=cut.source_in, duration=cut.duration,
                motion=cut.motion, fit="blur" if wide and info.kind == "image" else "cover",
            )
            frames = max(2, round(cut.duration * self.fps))
            cutaways.append((cut.start, frames / self.fps, self._scene_picture(stand_in, frames, f"B-roll {i}")))

        groups: list[tuple[list[Path], int, Placed]] = []
        run_files: list[Path] = []
        run_start = 0
        for p, picture in zip(placed, pictures):
            if not run_files:
                run_start = p.start
            run_files.append(picture)
            if p.overlap or p is placed[-1]:
                groups.append((run_files, run_start, p))
                run_files = []
        end = placed[-1].start + placed[-1].frames
        spec = {
            "pictures": [f.name for f in pictures], "overlaps": [(p.overlap, p.scene.transition_out.type) for p in placed],
            "cutaways": [(s, d, f.name) for s, d, f in cutaways], "ass": subtitles, "q": self.quality,
        }

        def build(out: Path) -> None:
            joined = []
            for i, (files, _, _) in enumerate(groups):
                target = self.tmp / f"group{i}.mp4"
                self._join(files, target)
                joined.append(target)
            if len(joined) == 1 and not cutaways and not subtitles and self.quality == "preview":
                os.replace(joined[0], out)
                return
            args: list[str] = []
            for file in [*joined, *(f for _, _, f in cutaways)]:
                args += ["-i", str(file)]
            # xfade needs a constant frame rate on both inputs.
            steady = f"setpts=PTS-STARTPTS,fps={self.fps},settb=1/90000,format=yuv420p"
            graph = [f"[0:v]{steady}[p0]"]
            last = "p0"
            for i in range(1, len(groups)):
                before = groups[i - 1][2]
                graph.append(f"[{i}:v]{steady}[g{i}]")
                graph.append(
                    f"[{last}][g{i}]xfade=transition={XFADE[before.scene.transition_out.type]}"
                    f":duration={before.overlap / self.fps:.5f}:offset={groups[i][1] / self.fps:.5f}[p{i}]"
                )
                last = f"p{i}"
            for i, (start, length, _) in enumerate(cutaways):
                n = len(joined) + i
                graph.append(f"[{n}:v]setpts=PTS-STARTPTS+{start:.4f}/TB[c{i}]")
                graph.append(f"[{last}][c{i}]overlay=eof_action=pass:enable='between(t,{start:.4f},{start + length:.4f})'[o{i}]")
                last = f"o{i}"
            if subtitles:
                (self.tmp / "text.ass").write_text(subtitles, encoding="utf-8")
                graph.append(f"[{last}]ass=filename=text.ass:fontsdir=fonts[t]")
                last = "t"
            graph.append(f"[{last}]format=yuv420p[v]")
            self._run(
                [*args, "-filter_complex", ";".join(graph), "-map", "[v]", "-an", "-frames:v", str(end), *self._encode(25, 18), str(out)],
                "Assembling picture", end / self.fps,
            )

        return self._make("Picture", spec, ".mp4", build)

    # -- sound --------------------------------------------------------------

    def _scene_sound(self, p: Placed, label: str) -> tuple[Path, bool]:
        scene = p.scene
        source = self._source(scene.asset_id, scene.title)
        audible = source.info.has_audio and not scene.audio.mute
        samples = round(p.frames * RATE / self.fps)
        spec = {
            "sound": source.sha256 if audible else None, "in": scene.source_in if audible else 0,
            "speed": scene.speed if audible else 1, "samples": samples,
            "gain": scene.audio.gain_db if audible else 0, "enhance": scene.audio.enhance_voice and audible,
        }

        def build(out: Path) -> None:
            fmt = ["-ar", str(RATE), "-ac", "2", "-c:a", "pcm_s16le"]
            if not audible:
                self._run(["-f", "lavfi", "-t", f"{samples / RATE + 1:.3f}", "-i", f"anullsrc=r={RATE}:cl=stereo", "-af", f"atrim=end_sample={samples}", *fmt, str(out)])
                return
            chain = []
            speed = scene.speed
            while speed < 0.5:
                chain.append("atempo=0.5")
                speed /= 0.5
            if abs(speed - 1) > 0.001:
                chain.append(f"atempo={speed:.4f}")
            if scene.audio.enhance_voice:
                chain += [
                    "highpass=f=80", "afftdn=nr=12:nf=-40", "equalizer=f=250:t=q:w=1:g=-2", "equalizer=f=3500:t=q:w=1:g=2.5",
                    "deesser=i=0.3", "acompressor=threshold=-20dB:ratio=3:attack=8:release=140:makeup=3",
                ]
            if scene.audio.gain_db:
                chain.append(f"volume={scene.audio.gain_db:.2f}dB")
            length = samples / RATE
            chain += [
                f"aresample={RATE}", f"apad=whole_len={samples}", f"atrim=end_sample={samples}",
                "afade=t=in:d=0.006", f"afade=t=out:st={max(0, length - 0.006):.4f}:d=0.006",
            ]
            self._run([
                "-ss", f"{scene.source_in:.3f}", "-t", f"{scene.source_duration + 0.1:.3f}", *ffmpeg.input_args(source.path),
                "-map", "0:a:0", "-vn", "-af", ",".join(chain), *fmt, str(out),
            ])

        return self._make(label, spec, ".wav", build), audible

    def _item_file(self, item: AudioItem, total: float) -> tuple[Path, float]:
        """The file for one sound item, and how long it should play."""
        if item.synth:
            natural = sound.SOUNDS[item.synth][0]
            length = natural or min(item.duration or total, total - item.start)
            inputs, chain = sound.recipe(item.synth, max(0.1, length))

            def build(out: Path) -> None:
                self._run([*inputs, "-af", chain, "-ar", str(RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)])

            return self._make(sound.SOUNDS[item.synth][1], {"synth": item.synth, "length": round(length, 3)}, ".wav", build), length
        source = self._source(item.asset_id, "A sound")
        if not source.info.has_audio:
            raise MediaError("The chosen music file has no sound in it.")
        room = total - item.start
        length = min(item.duration or room, room)
        if not item.loop:
            length = min(length, source.info.duration - item.source_in)
        return source.path, max(0.05, length)

    def _sound(self, placed: list[Placed]) -> Path | None:
        total = (placed[-1].start + placed[-1].frames) / self.fps
        sounds = [self._scene_sound(p, f"Sound {i}") for i, p in enumerate(placed, 1)]
        spoken = any(audible for _, audible in sounds)
        items = [a for a in self.timeline.audio if a.start < total]
        if not spoken and not items:
            return None
        files = [(item, *self._item_file(item, total)) for item in items]
        spec = {
            "sounds": [f.name for f, _ in sounds], "overlaps": [p.overlap for p in placed], "fps": self.fps,
            "levels": self.timeline.levels.model_dump(),
            "items": [
                (i.model_dump(exclude={"id"}), round(length, 3), self.sources[i.asset_id].sha256 if i.asset_id else None)
                for i, _, length in files
            ],
        }
        loud = -14 if spoken or any(i.role in {"music", "voiceover"} for i in items) else -24

        levels = self.timeline.levels

        def raw_mix(target_file: Path, original: float, music: float) -> None:
            args: list[str] = []
            graph: list[str] = []
            voice: list[str] = []
            run_files: list[Path] = []
            run_start, fade_in, n = 0, 0, 0
            for p, (file, _) in zip(placed, sounds):
                if not run_files:
                    run_start = p.start
                run_files.append(file)
                if p.overlap or p is placed[-1]:
                    target = self.tmp / f"sound{n}.wav"
                    if not target.exists():
                        self._join(run_files, target)
                    args += ["-i", str(target)]
                    length = (p.start + p.frames - run_start) / self.fps
                    chain = []
                    if fade_in:
                        chain.append(f"afade=t=in:d={fade_in / self.fps:.4f}:curve=qsin")
                    if p.overlap:
                        chain.append(f"afade=t=out:st={length - p.overlap / self.fps:.4f}:d={p.overlap / self.fps:.4f}:curve=qsin")
                    if original != 1:
                        chain.append(f"volume={original:.3f}")
                    chain.append(f"adelay=delays={round(run_start * RATE / self.fps)}S:all=1")
                    graph.append(f"[{n}:a]{','.join(chain)}[v{n}]")
                    voice.append(f"[v{n}]")
                    fade_in, run_files, n = p.overlap, [], n + 1
            over: list[str] = []
            ducked: list[str] = []
            for item, file, length in files:
                if item.loop and not item.synth:
                    args += ["-stream_loop", "-1", "-t", f"{item.source_in + length + 1:.3f}"]
                args += ["-i", str(file)]
                chain = [f"atrim=start={item.source_in if item.asset_id else 0:.3f}:duration={length:.3f}", "asetpts=PTS-STARTPTS", f"aresample={RATE}", "aformat=channel_layouts=stereo"]
                if item.fade_in:
                    chain.append(f"afade=t=in:d={min(item.fade_in, length / 2):.3f}")
                if item.fade_out:
                    d = min(item.fade_out, length / 2)
                    chain.append(f"afade=t=out:st={length - d:.3f}:d={d:.3f}")
                chain.append(f"volume={item.gain_db:.2f}dB")
                if item.role == "music" and music != 1:
                    chain.append(f"volume={music:.3f}")
                chain.append(f"adelay=delays={round(item.start * RATE)}S:all=1")
                graph.append(f"[{n}:a]{','.join(chain)}[i{n}]")
                (voice if item.role == "voiceover" else ducked if item.duck and (spoken or any(x.role == 'voiceover' for x in items)) else over).append(f"[i{n}]")
                n += 1

            # Every source has a set length. FFmpeg can spin forever on nested mixes of endless ones.
            def mix(labels: list[str], name: str) -> None:
                graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:dropout_transition=0,apad=whole_dur={total:.4f},atrim=duration={total:.4f}[{name}]")

            mix(voice, "speech")
            parts = ["[speech]"]
            if ducked:
                mix(ducked, "under")
                graph.append("[speech]asplit[speech1][key]")
                graph.append("[under][key]sidechaincompress=threshold=0.03:ratio=6:attack=25:release=350[low]")
                parts = ["[speech1]", "[low]"]
            parts += over
            mix(parts, "mix")
            self._run([*args, "-filter_complex", ";".join(graph), "-map", "[mix]", "-ar", str(RATE), "-c:a", "pcm_s16le", str(target_file)], "Mixing sound", total)

        def build(out: Path) -> None:
            raw = self.tmp / "mix.wav"
            raw_mix(raw, 1.0, 1.0)
            # Two passes: measure the mix, then apply one steady correction.
            target = f"loudnorm=I={loud}:TP=-1.5:LRA=11"
            log = self._run(["-i", str(raw), "-af", f"{target}:print_format=json", "-f", "null", "-"])
            found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", log)
            measured = json.loads(found[-1]) if found else {}
            level = measured.get("input_i", "-inf")
            adjusted = levels.original != 1 or levels.music != 1
            if adjusted:
                # Keep the correction measured at full level, so the user's volume choices survive it.
                shaped = self.tmp / "shaped.wav"
                raw_mix(shaped, levels.original, levels.music)
                gain = 0.0 if level == "-inf" or float(level) < -65 else max(-20.0, min(20.0, loud - float(level)))
                self._run(["-i", str(shaped), "-af", f"volume={gain:.2f}dB,alimiter=limit=0.84:level=disabled", "-ar", str(RATE), "-c:a", "pcm_s16le", str(out)])
                return
            if level == "-inf" or float(level) < -65:
                shutil.move(raw, out)
                return
            self._run([
                "-i", str(raw), "-af",
                f"{target}:linear=true:measured_I={level}:measured_TP={measured['input_tp']}:measured_LRA={measured['input_lra']}"
                f":measured_thresh={measured['input_thresh']}:offset={measured['target_offset']}",
                "-ar", str(RATE), "-c:a", "pcm_s16le", str(out),
            ])

        return self._make("Mix", spec, ".wav", build)

    # -- entry points -------------------------------------------------------

    def _disclosure(self) -> list[str]:
        used = [self.sources[i] for i in self.timeline.asset_ids() if i in self.sources]
        if any(s.simulated for s in used):
            note = "Contains simulated placeholder media. Made with Swappy Studio."
        elif any(s.generated for s in used):
            note = "Contains AI-generated media. Made with Swappy Studio."
        else:
            note = "Made with Swappy Studio."
        # Location and device details from the uploads are not carried over.
        return ["-map_metadata", "-1", "-metadata", f"comment={note}"]

    def render(self, out_dir: Path, name: str = "video") -> RenderResult:
        if not self.timeline.scenes:
            raise MediaError("There is nothing to render yet.")
        work = studio_settings.root / "tmp"
        work.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as folder:
            self.tmp = Path(folder)
            shutil.copytree(text.FONTS_DIR, self.tmp / "fonts", ignore=shutil.ignore_patterns("*.txt"))
            if self.timeline.output == "video":
                self._render_video(out_dir / f"{name}.mp4")
            else:
                self._render_stills(out_dir, name)
        trim_cache()
        self.on_progress(1, "Done")
        return self.result

    def _render_video(self, out: Path) -> None:
        placed = lay_out(self.timeline)
        starts = {p.scene.id: p.start / self.fps for p in placed}
        ends = {p.scene.id: (p.start + p.frames - p.overlap) / self.fps for p in placed}
        words = timeline_words(self.timeline, self.sources) if self.timeline.captions.enabled else []
        subtitles = text.build_ass(self.timeline, self.timeline.size, starts, ends, words)
        self.steps = 2 * len(placed) + len(self.timeline.cutaways) + sum(1 for a in self.timeline.audio if a.synth) + 3
        picture = self._picture(placed, subtitles)
        mix = self._sound(placed)
        args = ["-i", str(picture)]
        if mix:
            args += ["-i", str(mix), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
        self._run([*args, "-c:v", "copy", *self._disclosure(), "-movflags", "+faststart", str(out)])
        self.result.path = out

    def _render_stills(self, out_dir: Path, name: str) -> None:
        self.steps = len(self.timeline.scenes)
        files: list[Path] = []
        for i, scene in enumerate(self.timeline.scenes, 1):
            single = self.timeline.model_copy(update={"text": [t for t in self.timeline.text if t.scene_id == scene.id]})
            layer = text.build_ass(single, self.size, {scene.id: 0.0}, {scene.id: 10.0}, [])
            spec = {**self._picture_spec(scene, 1), "ass": layer, "still": True}

            def build(out: Path, scene: Scene = scene, layer: str = layer) -> None:
                inputs, graph = self._picture_args(scene, 1)
                graph = graph.replace(",scale=out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p[v]", ",setsar=1[base]")
                if layer:
                    (self.tmp / "text.ass").write_text(layer, encoding="utf-8")
                    graph += ";[base]ass=filename=text.ass:fontsdir=fonts[text]"
                last = "text" if layer else "base"
                # JPEG viewers assume full-range BT.601.
                graph += f";[{last}]scale=out_color_matrix=bt601:out_range=pc,format=yuvj444p[v]"
                self._run([*inputs, "-filter_complex", graph, "-map", "[v]", "-frames:v", "1", "-q:v", "2", "-update", "1", str(out)])

            label = "Photo" if len(self.timeline.scenes) == 1 else f"Slide {i}"
            made = self._make(label, spec, ".jpg", build)
            target = out_dir / (f"{name}.jpg" if len(self.timeline.scenes) == 1 else f"{name}-{i}.jpg")
            self._run(["-i", str(made), "-c", "copy", *self._disclosure(), "-update", "1", str(target)])
            files.append(target)
        self.result.path, self.result.extra = files[0], files[1:]
