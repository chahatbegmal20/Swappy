"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Check, Copy, Cpu, Download, Undo2 } from "lucide-react";
import { downloadTextFile } from "@/lib/api";
import { cn } from "@/lib/utils";
import { studio } from "./client";
import { useEditor } from "./editor-context";
import type { Capabilities, ChatMessage } from "./types";
import { Btn, nice } from "./ui";

const OPEN = { analysis: "View analysis", generate: "Review generation", export: "Open export", publish: "Open publishing" } as const;

export function Help() {
  const { state, api, id, caps, timeline, openDialog, openSide } = useEditor();
  const client = useQueryClient();
  const [text, setText] = useState(() => (typeof window === "undefined" ? "" : sessionStorage.getItem(`swappy_draft_${id}`) ?? ""));
  const [sending, setSending] = useState("");
  const [copied, setCopied] = useState(-1);
  useEffect(() => sessionStorage.removeItem(`swappy_draft_${id}`), [id]);
  const list = useRef<HTMLDivElement>(null);
  const { messages, pending_action: pending } = state.project;
  const ai = caps?.ai;
  const full = ai?.agent_tools === "full";

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending, pending?.id]);

  const ideas = !timeline
    ? state.assets.length
      ? ["Make a 15-second video from my media", "Generate an image of a sunlit studio backdrop"]
      : ["A 15-second cinematic video of Melbourne at night", "Generate an image of a ceramic cup on marble", "Suggest three hooks for my next video"]
    : timeline.output === "video"
      ? ["Make the opening more engaging", "Analyse this video", ...(full ? ["Make it look professionally filmed", "Create 3 clips"] : []), "Add captions", "Prepare it for Instagram Reels"]
      : ["Make it a bit warmer", "Analyse this image", "Crop it to 4:5", "Make it look like vintage film"];

  async function send(raw: string) {
    const wanted = raw.trim();
    if (!wanted || sending) return;
    setSending(wanted);
    setText("");
    const ok = await api.run("AI Help", () => studio.message(id, wanted, ai?.choose_model ? ai.selected_model : undefined));
    setSending("");
    if (!ok) setText(wanted);
  }

  function follow(m: ChatMessage) {
    if (m.open === "analysis") openSide("insights");
    else if (m.open) openDialog(m.open);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-[var(--st-line)] px-3 py-2">
        {ai?.choose_model ? (
          <select
            aria-label="AI Help model"
            className="st-input !min-h-7 !py-1 !text-xs"
            value={ai.selected_model}
            onChange={(e) => {
              const model = e.target.value;
              void api.run("Switching model", async () => {
                const next = await studio.chooseModel(model);
                client.setQueryData<Capabilities>(["studio-capabilities"], (c) => (c ? { ...c, ai: next } : c));
              });
            }}
          >
            {ai.chat_models.map((m) => (
              <option key={m.id} value={m.id} title={m.note}>
                {m.label}
              </option>
            ))}
          </select>
        ) : (
          <span className="flex-1 text-xs text-[var(--st-mute)]">{ai ? `${ai.tier_label} assistant` : "Assistant"}</span>
        )}
        <Btn icon size="sm" tone="ghost" aria-label="AI models and usage" title="AI models and usage" onClick={() => openDialog("models")}>
          <Cpu className="h-3.5 w-3.5" />
        </Btn>
      </div>

      <div ref={list} className="st-scroll min-h-0 flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
        {!messages.length && !sending && (
          <div className="st-rise">
            <p className="font-display text-lg font-medium">What should we work on?</p>
            <p className="mt-1 text-[13px] leading-relaxed text-[var(--st-mute)]">Ask for an edit, a new shot, a caption or feedback. Changes land on the timeline and can be undone.</p>
            <div className="mt-4 flex flex-col items-start gap-1.5">
              {ideas.map((i) => (
                <button key={i} type="button" className="st-chip text-left" onClick={() => setText(i)}>
                  {i}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => {
          const last = i === messages.length - 1;
          const undoable = last && m.version_id && m.version_id === state.version?.id && state.project.can_undo;
          return m.role === "user" ? (
            <Bubble key={`${m.at}-${i}`} text={m.text} />
          ) : (
            <div key={`${m.at}-${i}`} className={cn("group space-y-2", last && "st-fade")}>
              <p className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[var(--st-soft)]">{m.text}</p>
              <div className="flex flex-wrap items-center gap-1">
                  {m.tools?.map((t) => (
                    <span key={t} className="st-tag">{nice(t)}</span>
                  ))}
                  {m.model && <span className="text-[10.5px] text-[var(--st-mute)]">{m.model}{m.provider ? ` · ${m.provider}` : ""}</span>}
                  <span className="ml-auto flex transition-opacity lg:opacity-0 lg:focus-within:opacity-100 lg:group-hover:opacity-100">
                    <Btn icon size="sm" tone="ghost" aria-label="Copy reply" title="Copy reply" onClick={() => navigator.clipboard.writeText(m.text).then(() => setCopied(i)).catch(() => undefined)}>
                      {copied === i ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                    </Btn>
                    <Btn icon size="sm" tone="ghost" aria-label="Download reply" title="Download reply" onClick={() => downloadTextFile(`${state.project.title || "swappy"}-reply.txt`, m.text)}>
                      <Download className="h-3 w-3" />
                    </Btn>
                  </span>
              </div>
              {(m.open || undoable) && (
                <div className="flex flex-wrap gap-1.5">
                  {m.open && <Btn size="sm" onClick={() => follow(m)}>{OPEN[m.open]}</Btn>}
                  {undoable && (
                    <Btn size="sm" tone="ghost" onClick={() => api.run("Undoing", () => studio.undo(id))}>
                      <Undo2 className="h-3 w-3" /> Undo
                    </Btn>
                  )}
                </div>
              )}
            </div>
          );
        })}
        {pending && !sending && (
          <div className="st-fade flex gap-2">
            <Btn size="sm" tone="primary" disabled={!!api.busy} onClick={() => api.run("AI Help", () => studio.confirm(id, pending.id, true))}>
              Go ahead
            </Btn>
            <Btn size="sm" tone="ghost" disabled={!!api.busy} onClick={() => api.run("AI Help", () => studio.confirm(id, pending.id, false))}>
              Cancel
            </Btn>
          </div>
        )}
        {sending && (
          <>
            <Bubble text={sending} />
            <span className="st-dots block" role="status" aria-label="Working on it"><span /><span /><span /></span>
          </>
        )}
      </div>

      <div className="border-t border-[var(--st-line)] p-3">
        {messages.length > 0 && (
          <div className="st-scroll mb-2 flex gap-1.5 overflow-x-auto pb-1">
            {ideas.map((i) => (
              <button key={i} type="button" className="st-chip shrink-0" onClick={() => setText(i)}>
                {i}
              </button>
            ))}
          </div>
        )}
        <form
          className="flex items-end gap-2 rounded-2xl border border-[var(--st-line-strong)] bg-[var(--st-raise)] p-1.5 focus-within:border-[rgba(224,214,200,.6)]"
          onSubmit={(e) => {
            e.preventDefault();
            void send(text);
          }}
        >
          <textarea
            aria-label="Message AI Help"
            rows={2}
            maxLength={4000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send(text);
              }
            }}
            placeholder={timeline ? "Ask for a change…" : "Describe an idea or ask a question…"}
            className="min-w-0 flex-1 resize-none bg-transparent px-2 py-1.5 text-[13px] outline-none placeholder:text-[rgba(244,241,236,.38)] focus-visible:!outline-none"
          />
          <Btn icon tone="primary" type="submit" aria-label="Send" disabled={!text.trim() || !!sending}>
            <ArrowUp className="h-4 w-4" />
          </Btn>
        </form>
      </div>
    </div>
  );
}

function Bubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[88%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-[var(--st-hover)] px-3 py-2 text-[13px] leading-relaxed">{text}</p>
    </div>
  );
}
