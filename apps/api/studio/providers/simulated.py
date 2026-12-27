"""Stand-in provider for development and tests.

It draws a pattern with SIMULATED across it. It exists to exercise the real job,
budget and render paths without spending, and is off unless switched on.
"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from typing import Any

from apps.api.studio import ffmpeg
from apps.api.studio.config import studio_settings
from apps.api.studio.providers.base import GenRequest, Poll, ProviderError
from apps.api.studio.text import FONTS_DIR


class SimulatedProvider:
    name = "simulated"
    # Tests set these to exercise failure and recovery.
    fail_next: list[ProviderError] = []
    submissions: list[GenRequest] = []

    async def submit(self, endpoint: str, request: GenRequest) -> dict[str, Any]:
        SimulatedProvider.submissions.append(request)
        if SimulatedProvider.fail_next:
            raise SimulatedProvider.fail_next.pop(0)
        folder = studio_settings.root / "simulated"
        folder.mkdir(parents=True, exist_ok=True)
        font = folder / "font.ttf"
        if not font.exists():
            shutil.copy(FONTS_DIR / "Poppins-Bold.ttf", font)
        image = request.task in {"text_to_image", "image_edit"}
        name = f"{uuid.uuid4().hex}{'.jpg' if image else '.mp4'}"
        width, height = request.width // 4 * 2, request.height // 4 * 2
        hue = request.seed % 360
        if request.references and request.references[0][1].startswith("image/"):
            source = ["-loop", "1", "-framerate", "30", "-t", str(request.seconds), *ffmpeg.input_args(request.references[0][0])]
            look = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
        else:
            source = ["-f", "lavfi", "-t", str(request.seconds), "-i", f"gradients=s={width}x{height}:r=30:c0=0x1B2430:c1=0x7A5C3E:speed=0.03"]
            look = f"hue=h={hue},"
        size = width // 11
        label = f"drawtext=fontfile=font.ttf:text=SIMULATED:fontsize={size}:fontcolor=white@0.85:x=(w-tw)/2:y=(h-th)/2:box=1:boxcolor=black@0.45:boxborderw=18"
        output = ["-frames:v", "1", "-update", "1"] if image else ["-c:v", "libx264", "-preset", "ultrafast"]
        await asyncio.to_thread(
            ffmpeg.run, [*source, "-vf", f"{look}{label},format=yuv420p", *output, name], cwd=folder
        )
        return {"file": name}

    async def poll(self, reference: dict[str, Any]) -> Poll:
        return Poll("done", path=studio_settings.root / "simulated" / reference["file"])

    async def cancel(self, reference: dict[str, Any]) -> None:
        return None
