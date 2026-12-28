"use client";

import { useCallback, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { studio } from "./client";
import { isActive, type EditOp, type StudioState, type UploadRole } from "./types";

export interface Uploading {
  name: string;
  fraction: number;
}

export function useCapabilities() {
  return useQuery({ queryKey: ["studio-capabilities"], queryFn: studio.capabilities, staleTime: 60_000 });
}

/** Project state, polled while a job runs, plus one place that runs every change. */
export function useStudio(id: string) {
  const client = useQueryClient();
  const key = ["studio", id];
  const query = useQuery({
    queryKey: key,
    queryFn: () => studio.get(id),
    refetchInterval: (q) => (q.state.data?.jobs.some(isActive) ? 1500 : false),
  });
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notes, setNotes] = useState<string[]>([]);
  const [uploading, setUploading] = useState<Uploading | null>(null);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const [saved, setSaved] = useState<number | null>(null);

  /** Runs changes one after another, so a quick second edit is kept. Returns true if it worked. */
  const run = useCallback(
    (label: string, action: () => Promise<StudioState | unknown>) => {
      const next = queue.current.then(() => perform(label, action));
      queue.current = next;
      return next;

      async function perform(label: string, action: () => Promise<StudioState | unknown>) {
        setBusy(label);
        setError("");
        setNotes([]);
        try {
          // A poll that started earlier must not overwrite this newer result.
          await client.cancelQueries({ queryKey: ["studio", id] });
          const next = await action();
          if (next && typeof next === "object" && "project" in next) {
            client.setQueryData(["studio", id], next);
            setNotes((next as StudioState).notes ?? []);
          }
          setSaved(Date.now());
          return true;
        } catch (e) {
          setError(e instanceof Error ? e.message : "That didn't work. Try again.");
          return false;
        } finally {
          setBusy("");
          void client.invalidateQueries({ queryKey: ["studio", id] });
          void client.invalidateQueries({ queryKey: ["studio-projects"] });
        }
      }
    },
    [client, id],
  );

  const edit = useCallback((...ops: EditOp[]) => run("Saving", () => studio.edit(id, ops)), [id, run]);

  /** Uploads files in turn. With `sceneId`, the first one becomes that scene's picture. */
  const upload = useCallback(
    (files: File[], role: UploadRole, consent: boolean, sceneId?: string, place = false) =>
      run("Uploading", async () => {
        try {
          const added: string[] = [];
          for (const file of files) {
            setUploading({ name: file.name, fraction: 0 });
            const asset = await studio.upload(id, file, role, consent, (fraction) => setUploading({ name: file.name, fraction }));
            added.push(asset.id);
          }
          if (sceneId && added[0]) return await studio.setMedia(id, sceneId, added[0]);
          if (place && added.length && role !== "reference") return await studio.place(id, added.slice(0, 40));
          return undefined;
        } finally {
          setUploading(null);
        }
      }),
    [id, run],
  );

  return {
    state: query.data,
    loading: query.isLoading,
    loadError: query.error,
    reload: query.refetch,
    busy,
    saved,
    error,
    notes,
    uploading,
    dismiss: () => {
      setError("");
      setNotes([]);
    },
    run,
    edit,
    upload,
  };
}

export type StudioApi = ReturnType<typeof useStudio>;
