"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Loader2, Paperclip, Send, Sparkles, X } from "lucide-react";

import { api, downloadTextFile, type AgentChatMessage, type AgentThread } from "@/lib/api";
import {
  MEDIA_ACCEPT,
  WHISPER_MAX_BYTES,
  captureVideoStill,
  mediaKind,
} from "@/lib/media";
import { AuthGuard } from "@/components/auth-guard";
import { StudioShell } from "@/components/studio/studio-shell";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const EMPTY_MESSAGES: AgentChatMessage[] = [];

export default function AgentsPage() {
  return (
    <AuthGuard>
      <AgentsContent />
    </AuthGuard>
  );
}

function AgentsContent() {
  const queryClient = useQueryClient();
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const [message, setMessage] = useState(() =>
    typeof window === "undefined" ? "" : sessionStorage.getItem("swappy_agent_draft") || "",
  );
  const [projectTouched, setProjectTouched] = useState(false);
  const [projectChoice, setProjectChoice] = useState("");
  const [includeTrends, setIncludeTrends] = useState(true);
  const [live, setLive] = useState<AgentThread | null>(null);
  const [error, setError] = useState("");
  const [modelOverride, setModelOverride] = useState<string | null>(null);
  const [attachment, setAttachment] = useState<File | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const statusQuery = useQuery({
    queryKey: ["agent-status"],
    queryFn: () => api.getAgentStatus(),
  });

  const canChoose = !!statusQuery.data?.can_choose_model;
  const modelsQuery = useQuery({
    queryKey: ["agent-models", statusQuery.data?.plan],
    queryFn: () => api.getAgentModels(),
    enabled: canChoose,
  });

  const modelId = canChoose ? modelOverride || statusQuery.data?.preferred_model || "" : "";

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.getProjects(),
  });

  const threadQuery = useQuery({
    queryKey: ["agent-thread"],
    queryFn: () => api.getAgentThread(),
  });

  const saved = live ?? threadQuery.data;
  const messages = saved?.messages ?? EMPTY_MESSAGES;
  const threadId = saved?.thread_id || undefined;
  const projectId = projectTouched ? projectChoice : saved?.project_id || "";

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const chatMutation = useMutation({
    mutationFn: async () => {
      const text = message.trim() || "Look at this media and tell me the next change.";
      if (!attachment) {
        return api.agentChat({
          message: text,
          model: modelId || undefined,
          project_id: projectId || undefined,
          include_trends: includeTrends,
          thread_id: threadId,
        });
      }
      const kind = mediaKind(attachment.name, attachment.type);
      const form = new FormData();
      form.set("message", text);
      if (modelId) form.set("model", modelId);
      if (projectId) form.set("project_id", projectId);
      form.set("include_trends", includeTrends ? "true" : "false");
      if (threadId) form.set("thread_id", threadId);
      form.set("filename", attachment.name);
      form.set("mime", attachment.type || "");
      if (kind === "video") {
        const captured = await captureVideoStill(attachment);
        if (captured) {
          form.set("duration_seconds", String(captured.durationSeconds));
          form.set("still", captured.still, "still.jpg");
        }
      }
      if ((kind === "video" || kind === "audio" || kind === "image") && attachment.size <= WHISPER_MAX_BYTES) {
        form.set("file", attachment, attachment.name);
      }
      return api.agentChatMedia(form);
    },
    onSuccess: (data) => {
      const next: AgentThread = {
        thread_id: data.thread_id,
        project_id: data.project_id || null,
        messages: data.messages || [],
      };
      setLive(next);
      if (data.project_id) {
        setProjectTouched(true);
        setProjectChoice(data.project_id);
      }
      setMessage("");
      sessionStorage.removeItem("swappy_agent_draft");
      setAttachment(null);
      setError("");
      queryClient.setQueryData(["agent-thread"], next);
      queryClient.invalidateQueries({ queryKey: ["agent-status"] });
      if (data.project_id) queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Agent request failed");
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if ((!message.trim() && !attachment) || chatMutation.isPending) return;
    chatMutation.mutate();
  };

  const configured = statusQuery.data?.configured ?? true;
  const access = statusQuery.data?.groq_access || "trial";
  const locked = access === "locked";
  const paid = ["platinum", "radiant", "studio", "house"].includes(access);
  const trialsLeft = statusQuery.data?.trials_remaining;
  const remaining = statusQuery.data?.chats_remaining_today;
  const usageLabel = paid
    ? `${statusQuery.data?.plan || access} · ${remaining ?? "—"} left today`
    : typeof trialsLeft === "number"
      ? `${trialsLeft} free prompts left in this 28-day period`
      : "2 free prompts, refreshed every 28 days";

  return (
    <StudioShell
      title="AI help"
      subtitle="Ask for a hook, caption, script, or next edit. 2 free prompts are included, and they refresh every 28 days."
      actions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="rounded-xl border border-atelier px-3 py-1.5 text-xs text-muted-atelier hover:border-champagne/40 hover:text-pearl"
            onClick={() => {
              const empty: AgentThread = { thread_id: null, project_id: null, messages: [] };
              setLive(empty);
              setProjectTouched(true);
              setProjectChoice("");
              setMessage("");
              setAttachment(null);
              sessionStorage.removeItem("swappy_agent_draft");
              queryClient.setQueryData(["agent-thread"], empty);
              void api.clearAgentThread().catch(() => undefined);
            }}
          >
            New chat
          </button>
          <Link
            href="/subscriptions"
            className="rounded-xl border border-atelier px-3 py-1.5 text-xs text-muted-atelier hover:border-champagne/40 hover:text-pearl"
          >
            {usageLabel}
          </Link>
        </div>
      }
    >
      {!configured && (
        <div className="mb-6 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-pearl">
          AI help is not configured on the API yet. An admin needs to set{" "}
          <code className="text-champagne">GROQ_API_KEY</code> from Groq on the
          server.
        </div>
      )}

      {locked && (
        <div className="mb-6 rounded-2xl border border-champagne/30 bg-champagne/10 px-4 py-3 text-sm text-pearl">
          You&apos;ve used your 2 free prompts for this 28-day period.{" "}
          <Link href="/subscriptions" className="text-champagne underline-offset-2 hover:underline">
            Choose Radiant or Business Plus
          </Link>
          , or wait until they refresh.
        </div>
      )}

      <p className="mb-4 text-sm text-muted-atelier">
        To have AI edit your video directly,{" "}
        <Link href="/studio" className="text-champagne underline-offset-2 hover:underline">open a Studio project</Link>.
      </p>

      <div className={cn("mb-4 grid items-end gap-3", canChoose ? "md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]" : "md:grid-cols-[minmax(0,1fr)_auto]")}>
        {canChoose && (
        <label className="min-w-0 space-y-1.5">
          <span className="text-[11px] uppercase tracking-[0.2em] text-muted-atelier">
            Assistant model
          </span>
          <select
            value={modelId}
            onChange={(e) => {
              const next = e.target.value;
              setModelOverride(next);
              void api.updateAgentSettings({ preferred_model: next }).catch((err: unknown) =>
                setError(err instanceof Error ? err.message : "That model couldn't be selected."),
              );
            }}
            className="h-11 w-full rounded-xl border border-atelier bg-surface-raised px-3 text-sm text-pearl focus:border-champagne focus:outline-none"
          >
            {(modelsQuery.data || []).map((model) => (
              <option key={model.id} value={model.id}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
        )}
        <label className="min-w-0 space-y-1.5">
          <span className="text-[11px] uppercase tracking-[0.2em] text-muted-atelier">
            Project context
          </span>
          <select
            value={projectId}
            onChange={(e) => {
              setProjectTouched(true);
              setProjectChoice(e.target.value);
            }}
            className="h-11 w-full rounded-xl border border-atelier bg-surface-raised px-3 text-sm text-pearl focus:border-champagne focus:outline-none"
          >
            <option value="">No project yet</option>
            {(projectsQuery.data || []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>

        <label className="flex h-11 items-center gap-2 rounded-xl border border-atelier px-3 text-sm text-pearl">
          <input
            type="checkbox"
            checked={includeTrends}
            onChange={(e) => setIncludeTrends(e.target.checked)}
            className="accent-[color:var(--champagne)]"
          />
          Include trends
        </label>
      </div>

      <div className="flex min-h-[52vh] flex-col overflow-hidden rounded-2xl border border-atelier bg-surface/60">
        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-6">
          {!messages.length && (
            <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-16 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-champagne/30 bg-champagne/10 text-champagne">
                <Sparkles className="h-5 w-5" />
              </span>
              <p className="font-display text-xl text-pearl">Ask AI about your next post</p>
              <p className="text-sm text-muted-atelier">
                Ask for a hook, caption, script, or edit. You can start without a project.
                This chat stays when you leave the page.
              </p>
            </div>
          )}

          {messages.map((m, idx) => (
            <div
              key={`${m.role}-${idx}-${m.created_at || idx}`}
              className={cn(
                "max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap",
                m.role === "user"
                  ? "ml-auto bg-champagne/15 text-pearl"
                  : "mr-auto border border-atelier bg-canvas/80 text-pearl",
              )}
            >
              {m.content}
              {m.role === "user" && m.file_id && m.filename && (
                <button
                  type="button"
                  className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-atelier px-2.5 py-1 text-xs text-pearl hover:border-champagne/40"
                  onClick={() => {
                    void api.downloadAgentFile(m.file_id || "", m.filename || "upload").catch((err: unknown) =>
                      setError(err instanceof Error ? err.message : "Download failed"),
                    );
                  }}
                >
                  <Download className="h-3.5 w-3.5" />
                  Download upload
                </button>
              )}
              {m.role === "assistant" && m.content && (
                <button
                  type="button"
                  className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-champagne/40 px-2.5 py-1 text-xs text-champagne hover:bg-champagne/10"
                  onClick={() => {
                    const name =
                      (projectsQuery.data || []).find((p) => p.id === projectId)?.name ||
                      "swappy";
                    downloadTextFile(`${name}-edit.txt`, m.content);
                  }}
                >
                  <Download className="h-3.5 w-3.5" />
                  Download
                </button>
              )}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        <form
          onSubmit={onSubmit}
          className="border-t border-atelier bg-canvas/40 p-3 sm:p-4"
        >
          <p className="mb-2 text-xs text-muted-atelier">
            Ask AI to create the project. A file you upload stays on its message with Download.
            Image and video files are not produced on the free key.
          </p>
          {attachment && (
            <p className="mb-2 flex items-center gap-2 text-sm text-pearl">
              <span className="truncate">{attachment.name}</span>
              <button
                type="button"
                className="text-muted-atelier hover:text-pearl"
                onClick={() => setAttachment(null)}
                aria-label="Remove attachment"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </p>
          )}
          {error && (
            <p className="mb-2 text-sm text-rose-300">{error}</p>
          )}
          <div className="flex gap-2">
            <input
              ref={fileRef}
              type="file"
              className="hidden"
              accept={MEDIA_ACCEPT}
              onChange={(e) => {
                const next = e.target.files?.[0];
                if (next && mediaKind(next.name, next.type) !== "other") {
                  setAttachment(next);
                }
                e.target.value = "";
              }}
            />
            <Button
              type="button"
              variant="outline"
              className="shrink-0 self-end"
              disabled={chatMutation.isPending || !configured || locked}
              onClick={() => fileRef.current?.click()}
              aria-label="Attach video, audio, or image"
            >
              <Paperclip className="h-4 w-4" />
            </Button>
            <textarea
              value={message}
              onChange={(e) => {
                setMessage(e.target.value);
                sessionStorage.setItem("swappy_agent_draft", e.target.value);
              }}
              rows={2}
              placeholder="Ask for a recommendation, or ask AI to create a project…"
              className="min-h-[52px] flex-1 resize-none rounded-xl border border-atelier bg-surface-raised px-3 py-2.5 text-sm text-pearl placeholder:text-muted-atelier focus:border-champagne focus:outline-none"
              disabled={chatMutation.isPending || !configured || locked}
            />
            <Button
              type="submit"
              disabled={
                chatMutation.isPending ||
                (!message.trim() && !attachment) ||
                !configured ||
                locked
              }
              className="shrink-0 self-end"
            >
              {chatMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
            </Button>
          </div>
        </form>
      </div>
    </StudioShell>
  );
}
