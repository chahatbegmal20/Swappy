"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AuthGuard } from "@/components/auth-guard";
import { StudioShell } from "@/components/studio/studio-shell";
import { Button } from "@/components/ui/button";
import {
  exportEditedVideo,
  readMediaDuration,
  type EditorClip,
  type ExportFormat,
} from "@/lib/video-export";

function formatTime(seconds: number) {
  const safe = Math.max(0, seconds);
  const m = Math.floor(safe / 60);
  const s = Math.floor(safe % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export default function EditorPage() {
  return (
    <AuthGuard>
      <EditorStudio />
    </AuthGuard>
  );
}

function EditorStudio() {
  const previewRef = useRef<HTMLVideoElement>(null);
  const [clips, setClips] = useState<EditorClip[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [song, setSong] = useState<File | null>(null);
  const [songVolume, setSongVolume] = useState(0.8);
  const [clipVolume, setClipVolume] = useState(1);
  const [format, setFormat] = useState<ExportFormat>("reel");
  const [exporting, setExporting] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [downloadUrl, setDownloadUrl] = useState<string | null>(null);

  const selected = clips.find((clip) => clip.id === selectedId) ?? clips[0] ?? null;
  const totalDuration = useMemo(
    () => clips.reduce((sum, clip) => sum + Math.max(0, clip.trimEnd - clip.trimStart), 0),
    [clips],
  );

  useEffect(() => {
    return () => {
      clips.forEach((clip) => URL.revokeObjectURL(clip.url));
      if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    };
    // Only revoke on unmount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function addVideos(files: FileList | null) {
    if (!files?.length) return;
    setError("");
    const next: EditorClip[] = [];
    for (const file of Array.from(files)) {
      if (!file.type.startsWith("video/")) continue;
      const duration = await readMediaDuration(file);
      next.push({
        id: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        url: URL.createObjectURL(file),
        duration,
        trimStart: 0,
        trimEnd: duration,
      });
    }
    if (!next.length) {
      setError("Choose video files such as MP4, MOV, or WebM.");
      return;
    }
    setClips((current) => [...current, ...next]);
    setSelectedId((current) => current ?? next[0].id);
  }

  function updateClip(id: string, patch: Partial<EditorClip>) {
    setClips((current) => current.map((clip) => (clip.id === id ? { ...clip, ...patch } : clip)));
  }

  function moveClip(id: string, direction: -1 | 1) {
    setClips((current) => {
      const index = current.findIndex((clip) => clip.id === id);
      const nextIndex = index + direction;
      if (index < 0 || nextIndex < 0 || nextIndex >= current.length) return current;
      const copy = [...current];
      const [item] = copy.splice(index, 1);
      copy.splice(nextIndex, 0, item);
      return copy;
    });
  }

  function removeClip(id: string) {
    setClips((current) => {
      const target = current.find((clip) => clip.id === id);
      if (target) URL.revokeObjectURL(target.url);
      return current.filter((clip) => clip.id !== id);
    });
    setSelectedId((current) => (current === id ? null : current));
  }

  async function handleExport() {
    setError("");
    setExporting(true);
    setProgress(0);
    try {
      const blob = await exportEditedVideo({
        clips,
        song,
        songVolume,
        clipVolume,
        format,
        onProgress: setProgress,
      });
      if (downloadUrl) URL.revokeObjectURL(downloadUrl);
      const url = URL.createObjectURL(blob);
      setDownloadUrl(url);
      const link = document.createElement("a");
      link.href = url;
      link.download = `swappy-edit-${format}.webm`;
      link.click();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <StudioShell
      title="Editor"
      subtitle="Cut, merge, and add a song, then download a reel or short clip."
    >
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <section className="space-y-4 rounded-2xl border border-atelier bg-surface-raised/40 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-display text-lg text-pearl">Preview</h2>
            <p className="text-sm text-muted-atelier">
              {clips.length} clip{clips.length === 1 ? "" : "s"} · {formatTime(totalDuration)}
            </p>
          </div>
          <div className="overflow-hidden rounded-xl bg-black">
            {selected ? (
              <video
                ref={previewRef}
                key={selected.id}
                src={selected.url}
                controls
                className="mx-auto max-h-[520px] w-full bg-black"
                onLoadedMetadata={(event) => {
                  event.currentTarget.currentTime = selected.trimStart;
                }}
                onTimeUpdate={(event) => {
                  if (event.currentTarget.currentTime >= selected.trimEnd) {
                    event.currentTarget.pause();
                    event.currentTarget.currentTime = selected.trimStart;
                  }
                }}
              />
            ) : (
              <div className="flex h-72 items-center justify-center text-sm text-muted-atelier">
                Add video clips to start editing.
              </div>
            )}
          </div>
          <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-atelier px-4 py-8 text-center text-sm text-muted-atelier hover:bg-surface-raised/60">
            Add video clips
            <input
              type="file"
              accept="video/*"
              multiple
              className="hidden"
              onChange={(event) => {
                void addVideos(event.target.files);
                event.target.value = "";
              }}
            />
          </label>
        </section>

        <section className="space-y-4">
          <div className="rounded-2xl border border-atelier bg-surface-raised/40 p-4">
            <h2 className="font-display text-lg text-pearl">Timeline</h2>
            <div className="mt-3 space-y-3">
              {clips.map((clip, index) => (
                <div
                  key={clip.id}
                  className={`rounded-xl border px-3 py-3 ${
                    selected?.id === clip.id ? "border-champagne" : "border-atelier"
                  }`}
                >
                  <button
                    type="button"
                    className="w-full text-left text-sm text-pearl"
                    onClick={() => setSelectedId(clip.id)}
                  >
                    {index + 1}. {clip.file.name}
                  </button>
                  <p className="mt-1 text-xs text-muted-atelier">
                    Keep {formatTime(clip.trimStart)} to {formatTime(clip.trimEnd)}
                  </p>
                  <label className="mt-2 block text-xs text-muted-atelier">
                    Cut start
                    <input
                      type="range"
                      min={0}
                      max={Math.max(0, clip.trimEnd - 0.1)}
                      step={0.1}
                      value={clip.trimStart}
                      onChange={(event) =>
                        updateClip(clip.id, { trimStart: Number(event.target.value) })
                      }
                      className="mt-1 w-full"
                    />
                  </label>
                  <label className="mt-2 block text-xs text-muted-atelier">
                    Cut end
                    <input
                      type="range"
                      min={clip.trimStart + 0.1}
                      max={clip.duration || clip.trimEnd}
                      step={0.1}
                      value={clip.trimEnd}
                      onChange={(event) =>
                        updateClip(clip.id, { trimEnd: Number(event.target.value) })
                      }
                      className="mt-1 w-full"
                    />
                  </label>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button type="button" variant="outline" onClick={() => moveClip(clip.id, -1)}>
                      Up
                    </Button>
                    <Button type="button" variant="outline" onClick={() => moveClip(clip.id, 1)}>
                      Down
                    </Button>
                    <Button type="button" variant="outline" onClick={() => removeClip(clip.id)}>
                      Remove
                    </Button>
                  </div>
                </div>
              ))}
              {!clips.length && (
                <p className="text-sm text-muted-atelier">No clips yet. Add videos to merge them in order.</p>
              )}
            </div>
          </div>

          <div className="space-y-3 rounded-2xl border border-atelier bg-surface-raised/40 p-4">
            <h2 className="font-display text-lg text-pearl">Sound and export</h2>
            <label className="block text-sm text-muted-atelier">
              Add a song
              <input
                type="file"
                accept="audio/*"
                className="mt-1 block w-full text-sm"
                onChange={(event) => setSong(event.target.files?.[0] ?? null)}
              />
            </label>
            {song && <p className="text-xs text-muted-atelier">{song.name}</p>}
            <label className="block text-xs text-muted-atelier">
              Clip sound
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={clipVolume}
                onChange={(event) => setClipVolume(Number(event.target.value))}
                className="mt-1 w-full"
              />
            </label>
            <label className="block text-xs text-muted-atelier">
              Song volume
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={songVolume}
                onChange={(event) => setSongVolume(Number(event.target.value))}
                className="mt-1 w-full"
              />
            </label>
            <label className="block text-sm text-muted-atelier">
              Format
              <select
                value={format}
                onChange={(event) => setFormat(event.target.value as ExportFormat)}
                className="mt-1 w-full rounded-lg border border-atelier bg-canvas px-3 py-2 text-pearl"
              >
                <option value="reel">Reel / short, 9:16</option>
                <option value="square">Square, 1:1</option>
                <option value="wide">Wide, 16:9</option>
              </select>
            </label>
            {error && <p className="text-sm text-red-400">{error}</p>}
            <Button type="button" onClick={() => void handleExport()} loading={exporting} disabled={!clips.length}>
              Export and download
            </Button>
            {exporting && (
              <p className="text-xs text-muted-atelier">Exporting {Math.round(progress * 100)}%</p>
            )}
            {downloadUrl && (
              <a href={downloadUrl} download={`swappy-edit-${format}.webm`} className="block text-sm text-champagne">
                Download the edit again
              </a>
            )}
            <p className="text-xs text-muted-atelier">
              After download, open Score and upload the clip to use it as content.
            </p>
          </div>
        </section>
      </div>
    </StudioShell>
  );
}
