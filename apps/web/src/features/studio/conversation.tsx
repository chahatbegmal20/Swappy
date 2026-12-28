"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { FIELD } from "./controls";
import type { StudioState } from "./types";
import type { StudioApi } from "./use-studio";

const START = [
  "A 20-second cinematic video of Melbourne at night",
  "Turn my product photos into a 15-second ad for Instagram",
  "Edit my talking video for Instagram: cut the pauses, add a hook and captions",
  "Make my photo look like it was taken on a Canon 350D in a café",
];
const VIDEO_NEXT = [
  "Make the lighting warmer",
  "Cut it to 15 seconds",
  "Add captions",
  "Remove the background music",
  "Make it handheld",
];
const PHOTO_NEXT = ["Make it a bit warmer", "Make it look like vintage film", "Brighten the shadows", "Crop it to 1:1"];

export function Conversation({ state, api }: { state: StudioState; api: StudioApi }) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const { messages, id } = state.project;
  const ideas = !state.version ? START : state.version.timeline.output === "video" ? VIDEO_NEXT : PHOTO_NEXT;

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages.length, sending]);

  async function submit() {
    const wanted = text.trim();
    if (!wanted || api.busy) return;
    setSending(wanted);
    setText("");
    const worked = await api.run("Working on it", () => studio.message(id, wanted));
    setSending("");
    // Give the words back if the request failed, so nothing has to be typed again.
    if (!worked) setText(wanted);
  }

  return (
    <section className="flex h-[32rem] flex-col rounded-2xl border border-atelier bg-surface/60 xl:h-[calc(100vh-9rem)] xl:min-h-[32rem]">
      <div ref={list} className="flex-1 space-y-3 overflow-y-auto p-4" aria-live="polite">
        {!messages.length && !sending && (
          <div className="text-sm leading-relaxed text-muted-atelier">
            <p className="font-display text-lg text-pearl">What do you want to make?</p>
            <p className="mt-2">Add any clips or photos under Files first, then describe the result you want.</p>
          </div>
        )}
        {messages.map((m, i) => (
          <Bubble key={`${m.at}-${i}`} mine={m.role === "user"} text={m.text} />
        ))}
        {sending && (
          <>
            <Bubble mine text={sending} />
            <p className="animate-pulse text-sm text-muted-atelier">Working on it…</p>
          </>
        )}
      </div>

      <div className="border-t border-atelier p-3">
        <div className="mb-2 flex gap-2 overflow-x-auto pb-1">
          {ideas.map((idea) => (
            <button
              key={idea}
              type="button"
              onClick={() => setText(idea)}
              className="shrink-0 rounded-full border border-atelier px-3 py-1.5 text-xs text-muted-atelier transition hover:border-champagne/40 hover:text-pearl"
            >
              {idea.length > 44 ? `${idea.slice(0, 42)}…` : idea}
            </button>
          ))}
        </div>
        <div className="flex items-end gap-2">
          <textarea
            aria-label="Describe what you want"
            rows={3}
            maxLength={4000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void submit();
              }
            }}
            placeholder={state.version ? "Say what to change…" : "Describe what you want to make…"}
            className={cn(FIELD, "resize-none")}
          />
          <Button aria-label="Send" onClick={submit} disabled={!text.trim() || !!api.busy} className="px-3">
            <ArrowUp className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </section>
  );
}

function Bubble({ mine, text }: { mine: boolean; text: string }) {
  return (
    <div className={cn("flex", mine && "justify-end")}>
      <p
        className={cn(
          "max-w-[90%] whitespace-pre-wrap break-words rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed text-pearl",
          mine ? "bg-champagne/15" : "border border-atelier bg-surface-raised",
        )}
      >
        {text}
      </p>
    </div>
  );
}
