"use client";

import { useState, type RefObject } from "react";
import { Columns2, Download, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { mediaUrl, studio } from "./client";
import { Progress } from "./controls";
import { isActive, type Asset, type StudioState } from "./types";
import type { StudioApi } from "./use-studio";

const newest = (list: Asset[]) => [...list].sort((a, b) => b.created_at.localeCompare(a.created_at));

/** Renders of the current version, best first, and the newest one of any other version. */
export function pickRenders(state: StudioState) {
  const versionId = state.version?.id;
  const mine = newest(state.renders.filter((r) => r.provenance.version_id === versionId));
  const finals = mine.filter((r) => r.provenance.quality === "final");
  const current = finals.length ? finals : mine;
  const older = newest(state.renders.filter((r) => r.provenance.version_id !== versionId))[0];
  return { current: [...current].reverse(), finals: [...finals].reverse(), older };
}

function Show({ asset, player, onTime }: { asset: Asset; player?: RefObject<HTMLVideoElement | null>; onTime?: (t: number) => void }) {
  const box = "mx-auto max-h-[62vh] max-w-full rounded-xl bg-black";
  if (asset.info.kind === "video") {
    return (
      <video
        key={asset.id}
        ref={player}
        src={mediaUrl(asset.url)}
        poster={asset.poster_url ? mediaUrl(asset.poster_url) : undefined}
        controls
        playsInline
        preload="metadata"
        className={box}
        onTimeUpdate={(e) => onTime?.(e.currentTarget.currentTime)}
      />
    );
  }
  // Signed, short-lived links can't go through the image optimiser.
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={mediaUrl(asset.url)} alt={asset.filename} className={box} />;
}

export function Preview({
  state,
  api,
  player,
  onTime,
  canRender,
}: {
  state: StudioState;
  api: StudioApi;
  player: RefObject<HTMLVideoElement | null>;
  onTime: (t: number) => void;
  canRender: boolean;
}) {
  const [comparing, setComparing] = useState(false);
  const { id, title } = state.project;
  const timeline = state.version?.timeline;
  const { current, finals, older } = pickRenders(state);
  const job = state.jobs.find(isActive);
  const failed = state.jobs.find((j) => j.version_id === state.version?.id);
  const original =
    timeline?.output === "image" ? state.assets.find((a) => a.id === timeline.scenes[0]?.asset_id) : undefined;
  const before = original ?? older;
  const shown = current.length ? current : older ? [older] : [];
  const stale = !current.length && !!older;
  const hasWords = timeline?.captions.enabled && state.assets.some((a) => a.has_transcript);

  return (
    <section className="rounded-2xl border border-atelier bg-surface/60 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-atelier">
          {state.version && <Badge>Version {state.version.number}</Badge>}
          {finals.length > 0 && <Badge variant="success">Full quality</Badge>}
          {stale && <span>Showing an earlier version</span>}
          {shown.some((r) => r.provenance.simulated) && <Badge variant="warning">Contains test placeholders</Badge>}
          {shown.some((r) => r.provenance.contains_ai_media && !r.provenance.simulated) && <Badge variant="info">Contains AI media</Badge>}
        </div>
        <div className="flex flex-wrap gap-2">
          {before && current.length > 0 && (
            <Button size="sm" variant="ghost" aria-pressed={comparing} onClick={() => setComparing(!comparing)}>
              <Columns2 className="h-4 w-4" />
              {comparing ? "Stop comparing" : "Compare"}
            </Button>
          )}
          {hasWords && (
            <Button size="sm" variant="secondary" onClick={() => api.run("Saving captions", () => studio.captions(id, title))}>
              <Download className="h-4 w-4" />
              Captions
            </Button>
          )}
          {finals.length > 0 ? (
            finals.map((f, i) => (
              <a
                key={f.id}
                href={mediaUrl(f.url, true)}
                className="cta-primary inline-flex h-8 items-center gap-1.5 rounded-xl px-3 text-sm font-medium"
              >
                <Download className="h-4 w-4" />
                {finals.length > 1 ? `Slide ${i + 1}` : "Download"}
              </a>
            ))
          ) : (
            <Button
              size="sm"
              disabled={!state.ready_to_render || !canRender || !!api.busy || job?.params.quality === "final"}
              onClick={() => api.run("Starting the export", () => studio.render(id, "final"))}
            >
              Export full quality
            </Button>
          )}
        </div>
      </div>

      {comparing && before && current[0] ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <figure>
            <figcaption className="mb-2 text-center text-xs text-muted-atelier">{original ? "Original" : "Earlier version"}</figcaption>
            <Show asset={before} />
          </figure>
          <figure>
            <figcaption className="mb-2 text-center text-xs text-muted-atelier">Now</figcaption>
            <Show asset={current[0]} />
          </figure>
        </div>
      ) : shown.length > 1 ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {shown.map((s) => (
            <Show key={s.id} asset={s} />
          ))}
        </div>
      ) : shown[0] ? (
        <Show asset={shown[0]} player={player} onTime={onTime} />
      ) : (
        <div className="flex min-h-56 items-center justify-center rounded-xl border border-dashed border-atelier px-6 text-center text-sm text-muted-atelier">
          {!state.version
            ? "Your preview will appear here."
            : !state.ready_to_render
              ? "The preview appears once every scene has a clip or photo."
              : !canRender
                ? "Rendering is switched off on this server."
                : job
                  ? "Making your preview."
                  : "There is no preview of this version yet."}
        </div>
      )}

      {job && (
        <div className="mt-4 flex items-center gap-3">
          <div className="min-w-0 flex-1">
            <Progress
              value={job.progress}
              label={`${job.kind === "generate" ? "Making shots" : job.params.quality === "final" ? "Exporting" : "Making a preview"}: ${job.stage}`}
            />
          </div>
          <Button size="sm" variant="ghost" onClick={() => api.run("Cancelling", () => studio.cancel(id, job.id))}>
            <X className="h-4 w-4" />
            Cancel
          </Button>
        </div>
      )}
      {!job && failed?.kind === "render" && (failed.state === "failed" || failed.state === "cancelled") && (
        <div role="alert" className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#b45a5a]/40 px-3 py-2 text-sm text-pearl">
          <span>{failed.state === "cancelled" ? "This render was cancelled." : failed.error}</span>
          <Button size="sm" variant="secondary" onClick={() => api.run("Trying again", () => studio.render(id, failed.params.quality ?? "preview"))}>
            Try again
          </Button>
        </div>
      )}
    </section>
  );
}
