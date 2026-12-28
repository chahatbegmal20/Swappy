"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { StudioShell } from "@/components/studio/studio-shell";
import { Button } from "@/components/ui/button";
import { studio } from "./client";
import { FIELD } from "./controls";
import { useCapabilities } from "./use-studio";

export function Library() {
  const router = useRouter();
  const client = useQueryClient();
  const { data: capabilities } = useCapabilities();
  const projects = useQuery({ queryKey: ["studio-projects"], queryFn: studio.list });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState("");
  const unavailable = capabilities && !capabilities.storage;

  async function start(prompt: string) {
    setBusy(prompt ? "plan" : "blank");
    setError("");
    try {
      const { project } = await studio.create("economy");
      if (prompt) {
        try {
          await studio.message(project.id, prompt);
        } catch (e) {
          setError(e instanceof Error ? e.message : "The plan couldn't be started.");
          setBusy("");
          return;
        }
      }
      router.push(`/studio/${project.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The project couldn't be started.");
      setBusy("");
    }
  }

  async function remove(id: string) {
    setError("");
    try {
      await studio.remove(id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The project couldn't be deleted.");
    }
    setDeleting("");
    void client.invalidateQueries({ queryKey: ["studio-projects"] });
  }

  return (
    <StudioShell title="Studio" subtitle="Describe a video or photo, then change it by saying what you want.">
      {unavailable && (
        <p role="status" className="mb-6 rounded-xl border border-champagne/35 bg-champagne/5 px-4 py-3 text-sm text-pearl">
          The Studio isn&apos;t set up on this server yet, so new projects can&apos;t be started.
        </p>
      )}
      {error && (
        <p role="alert" className="mb-6 rounded-xl border border-[#b45a5a]/50 bg-[#b45a5a]/10 px-4 py-3 text-sm text-pearl">
          {error}
        </p>
      )}
      <form
        className="rounded-2xl border border-atelier bg-surface/60 p-5"
        onSubmit={(e) => {
          e.preventDefault();
          void start(text.trim());
        }}
      >
        <label htmlFor="studio-prompt" className="font-display text-xl text-pearl">
          What do you want to make?
        </label>
        <textarea
          id="studio-prompt"
          rows={3}
          maxLength={4000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="A 20-second cinematic video of Melbourne at night"
          className={`${FIELD} mt-3 resize-none`}
        />
        <div className="mt-3 flex flex-wrap gap-3">
          <Button type="submit" loading={busy === "plan"} disabled={!text.trim() || !!busy || unavailable}>
            Plan it
          </Button>
          <Button type="button" variant="secondary" loading={busy === "blank"} disabled={!!busy || unavailable} onClick={() => start("")}>
            Start with my own files
          </Button>
        </div>
      </form>

      <h2 className="font-display mb-4 mt-10 text-2xl text-pearl">Your projects</h2>
      {projects.isLoading ? (
        <p className="text-sm text-muted-atelier">Loading…</p>
      ) : projects.error ? (
        <div role="alert" className="flex items-center gap-4 text-sm text-pearl">
          <span>Your projects couldn&apos;t be loaded.</span>
          <Button size="sm" variant="secondary" onClick={() => projects.refetch()}>
            Try again
          </Button>
        </div>
      ) : !projects.data?.length ? (
        <p className="rounded-2xl border border-dashed border-atelier px-6 py-12 text-center text-sm text-muted-atelier">Nothing here yet.</p>
      ) : (
        <ul className="divide-y divide-[color:var(--border)] rounded-2xl border border-atelier bg-surface/60">
          {projects.data.map((p) => (
            <li key={p.id} className="flex items-center gap-3 px-5 py-3">
              <Link href={`/studio/${p.id}`} className="min-w-0 flex-1 py-1 hover:text-champagne">
                <span className="block truncate text-pearl">{p.title}</span>
                <span className="text-xs text-muted-atelier">Changed {new Date(p.updated_at).toLocaleString("en-AU")}</span>
              </Link>
              {deleting === p.id ? (
                <>
                  <span className="text-xs text-muted-atelier">Delete it and its files?</span>
                  <Button size="sm" variant="danger" onClick={() => remove(p.id)}>
                    Delete
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setDeleting("")}>
                    Keep
                  </Button>
                </>
              ) : (
                <Button size="sm" variant="ghost" aria-label={`Delete ${p.title}`} onClick={() => setDeleting(p.id)}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </StudioShell>
  );
}
