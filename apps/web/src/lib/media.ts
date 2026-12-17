const VIDEO_EXT = new Set(["mp4", "m4v", "mov", "webm", "mkv", "avi", "mpeg", "mpg"]);
const AUDIO_EXT = new Set(["mp3", "wav", "m4a", "aac", "ogg", "flac", "mpga"]);
const IMAGE_EXT = new Set(["jpg", "jpeg", "png", "gif", "webp"]);
const DOC_EXT = new Set(["pdf", "txt"]);

export const MEDIA_ACCEPT = [
  "video/*",
  "audio/*",
  "image/*",
  ".mp4",
  ".m4v",
  ".mov",
  ".webm",
  ".mkv",
  ".avi",
  ".mpeg",
  ".mpg",
  ".mp3",
  ".wav",
  ".m4a",
  ".aac",
  ".ogg",
  ".flac",
  ".jpg",
  ".jpeg",
  ".png",
  ".gif",
  ".webp",
  ".pdf",
].join(",");

export type MediaKind = "video" | "audio" | "image" | "document" | "other";

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot + 1).toLowerCase() : "";
}

export function mediaKind(name: string, mime: string | undefined): MediaKind {
  const mimeL = (mime || "").split(";")[0].trim().toLowerCase();
  const ext = extensionOf(name || "");
  if (mimeL.startsWith("video/") || VIDEO_EXT.has(ext)) return "video";
  if (mimeL.startsWith("audio/") || AUDIO_EXT.has(ext)) return "audio";
  if (mimeL.startsWith("image/") || IMAGE_EXT.has(ext)) return "image";
  if (mimeL === "application/pdf" || DOC_EXT.has(ext)) return "document";
  return "other";
}

export function mimeForKind(kind: MediaKind, mime: string | undefined): string {
  if (mime) return mime;
  if (kind === "video") return "video/mp4";
  if (kind === "audio") return "audio/mpeg";
  if (kind === "image") return "image/jpeg";
  if (kind === "document") return "application/pdf";
  return "application/octet-stream";
}

/** Free Groq Whisper accepts a video or audio file up to 25 MB. */
export const WHISPER_MAX_BYTES = 25 * 1024 * 1024;

export function captureVideoStill(
  file: File,
): Promise<{ still: Blob; durationSeconds: number } | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const video = document.createElement("video");
    video.preload = "auto";
    video.muted = true;
    video.playsInline = true;
    video.src = url;

    const finish = (value: { still: Blob; durationSeconds: number } | null) => {
      URL.revokeObjectURL(url);
      resolve(value);
    };

    video.onerror = () => finish(null);
    video.onloadeddata = () => {
      const duration = Number.isFinite(video.duration) ? video.duration : 0;
      const target = duration > 0 ? Math.min(1, duration / 2) : 0;
      const draw = () => {
        const width = video.videoWidth || 640;
        const height = video.videoHeight || 360;
        const scale = Math.min(1, 768 / width);
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          finish(null);
          return;
        }
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          (blob) => {
            if (!blob) {
              finish(null);
              return;
            }
            finish({ still: blob, durationSeconds: duration });
          },
          "image/jpeg",
          0.72,
        );
      };
      if (target > 0) {
        video.onseeked = draw;
        video.currentTime = target;
      } else {
        draw();
      }
    };
  });
}
