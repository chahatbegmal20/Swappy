export type EditorClip = {
  id: string;
  file: File;
  url: string;
  duration: number;
  trimStart: number;
  trimEnd: number;
};

export type ExportFormat = "reel" | "square" | "wide";

const FORMAT_SIZE: Record<ExportFormat, { width: number; height: number }> = {
  reel: { width: 720, height: 1280 },
  square: { width: 720, height: 720 },
  wide: { width: 1280, height: 720 },
};

function waitForEvent(target: EventTarget, event: string) {
  return new Promise<void>((resolve, reject) => {
    const onOk = () => {
      cleanup();
      resolve();
    };
    const onErr = () => {
      cleanup();
      reject(new Error("Could not read that media file."));
    };
    const cleanup = () => {
      target.removeEventListener(event, onOk);
      target.removeEventListener("error", onErr);
    };
    target.addEventListener(event, onOk, { once: true });
    target.addEventListener("error", onErr, { once: true });
  });
}

export async function readMediaDuration(file: File): Promise<number> {
  const url = URL.createObjectURL(file);
  const media = document.createElement(file.type.startsWith("audio/") ? "audio" : "video");
  media.preload = "metadata";
  media.src = url;
  try {
    await waitForEvent(media, "loadedmetadata");
    if (Number.isFinite(media.duration) && media.duration > 0) {
      return media.duration;
    }
    media.currentTime = 1e101;
    await waitForEvent(media, "timeupdate");
    const duration = Number.isFinite(media.duration) ? media.duration : 0;
    media.currentTime = 0;
    return duration;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function drawCover(
  ctx: CanvasRenderingContext2D,
  video: HTMLVideoElement,
  width: number,
  height: number,
) {
  const vw = video.videoWidth || width;
  const vh = video.videoHeight || height;
  const scale = Math.max(width / vw, height / vh);
  const dw = vw * scale;
  const dh = vh * scale;
  ctx.fillStyle = "#070708";
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(video, (width - dw) / 2, (height - dh) / 2, dw, dh);
}

function pickMimeType() {
  const types = [
    "video/webm;codecs=vp9,opus",
    "video/webm;codecs=vp8,opus",
    "video/webm",
  ];
  return types.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

export async function exportEditedVideo(options: {
  clips: EditorClip[];
  song?: File | null;
  songVolume: number;
  clipVolume: number;
  format: ExportFormat;
  onProgress?: (ratio: number) => void;
}): Promise<Blob> {
  const { clips, song, songVolume, clipVolume, format, onProgress } = options;
  if (!clips.length) throw new Error("Add at least one video clip.");
  if (typeof MediaRecorder === "undefined") {
    throw new Error("This browser cannot export video. Try Chrome or Edge.");
  }

  const { width, height } = FORMAT_SIZE[format];
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser cannot draw the edit.");

  const audioCtx = new AudioContext();
  const dest = audioCtx.createMediaStreamDestination();
  const clipGain = audioCtx.createGain();
  clipGain.gain.value = clipVolume;
  clipGain.connect(dest);

  let songEl: HTMLAudioElement | null = null;
  if (song) {
    songEl = document.createElement("audio");
    songEl.src = URL.createObjectURL(song);
    songEl.loop = true;
    const songSource = audioCtx.createMediaElementSource(songEl);
    const songGain = audioCtx.createGain();
    songGain.gain.value = songVolume;
    songSource.connect(songGain);
    songGain.connect(dest);
  }

  const canvasStream = canvas.captureStream(30);
  const mixed = new MediaStream([
    ...canvasStream.getVideoTracks(),
    ...dest.stream.getAudioTracks(),
  ]);

  const mimeType = pickMimeType();
  const recorder = new MediaRecorder(mixed, mimeType ? { mimeType } : undefined);
  const chunks: BlobPart[] = [];
  recorder.ondataavailable = (event) => {
    if (event.data.size) chunks.push(event.data);
  };

  const stopped = new Promise<Blob>((resolve, reject) => {
    recorder.onstop = () => resolve(new Blob(chunks, { type: recorder.mimeType || "video/webm" }));
    recorder.onerror = () => reject(new Error("Export failed."));
  });

  await audioCtx.resume();
  recorder.start(200);
  if (songEl) {
    await songEl.play();
  }

  const total = clips.reduce((sum, clip) => sum + Math.max(0.1, clip.trimEnd - clip.trimStart), 0);
  let done = 0;

  try {
    for (const clip of clips) {
      const video = document.createElement("video");
      video.playsInline = true;
      video.preload = "auto";
      video.muted = false;
      video.style.position = "fixed";
      video.style.left = "-9999px";
      video.style.width = "16px";
      video.style.height = "16px";
      video.style.opacity = "0";
      document.body.appendChild(video);
      video.src = clip.url;
      try {
        await waitForEvent(video, "loadeddata");
        const clipSource = audioCtx.createMediaElementSource(video);
        clipSource.connect(clipGain);

        if (Math.abs(video.currentTime - clip.trimStart) > 0.05) {
          video.currentTime = clip.trimStart;
          await waitForEvent(video, "seeked");
        }
        await video.play();

        await new Promise<void>((resolve) => {
          let finished = false;
          const finish = () => {
            if (finished) return;
            finished = true;
            video.pause();
            video.removeEventListener("timeupdate", onTime);
            video.removeEventListener("ended", finish);
            resolve();
          };
          const onTime = () => {
            drawCover(ctx, video, width, height);
            const played = Math.max(0, video.currentTime - clip.trimStart);
            onProgress?.(Math.min(0.99, (done + played) / total));
            if (video.currentTime >= clip.trimEnd - 0.04 || video.ended) finish();
          };
          const tick = () => {
            if (finished) return;
            onTime();
            if (!finished) requestAnimationFrame(tick);
          };
          video.addEventListener("timeupdate", onTime);
          video.addEventListener("ended", finish);
          tick();
        });

        clipSource.disconnect();
      } finally {
        video.pause();
        video.removeAttribute("src");
        video.load();
        video.remove();
      }
      done += Math.max(0.1, clip.trimEnd - clip.trimStart);
    }
  } finally {
    if (songEl) {
      songEl.pause();
      URL.revokeObjectURL(songEl.src);
    }
    if (recorder.state !== "inactive") recorder.stop();
    canvasStream.getTracks().forEach((track) => track.stop());
    await audioCtx.close();
  }

  onProgress?.(1);
  return stopped;
}
