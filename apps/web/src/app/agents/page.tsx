"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Send, Sparkles } from "lucide-react";

import { api, type AgentChatMessage } from "@/lib/api";
import { AuthGuard } from "@/components/auth-guard";
import { StudioShell } from "@/components/studio/studio-shell";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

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
  const [message, setMessage] = useState("");
  const [projectId, setProjectId] = useState("");
  const [includeTrends, setIncludeTrends] = useState(true);
  const [threadId, setThreadId] = useState<string | undefined>();
  const [messages, setMessages] = useState<AgentChatMessage[]>([]);
  const [error, setError] = useState("");

  const statusQuery = useQuery({
    queryKey: ["agent-status"],
    queryFn: () => api.getAgentStatus(),
  });

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.getProjects(),
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const chatMutation = useMutation({
    mutationFn: () =>
      api.agentChat({
        message: message.trim(),
        project_id: projectId || undefined,
        include_trends: includeTrends,
        thread_id: threadId,
      }),
    onSuccess: (data) => {
      setThreadId(data.thread_id);
      setMessages(data.messages || []);
      setMessage("");
      setError("");
      queryClient.invalidateQueries({ queryKey: ["agent-status"] });
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Agent request failed");
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!message.trim() || chatMutation.isPending) return;
    chatMutation.mutate();
  };

  const configured = statusQuery.data?.configured ?? true;
  const access = statusQuery.data?.groq_access || "trial";
  const locked = access === "locked";
  const paid = access === "platinum" || access === "radiant";
  const trialsLeft = statusQuery.data?.trials_remaining;
  const remaining = statusQuery.data?.chats_remaining_today;
  const usageLabel = paid
    ? `${statusQuery.data?.plan || access} · ${remaining ?? "—"} left today`
    : typeof trialsLeft === "number"
      ? `${trialsLeft} free AI uses left`
      : "2 free AI uses";

  return (
    <StudioShell
      title="Agents"
      subtitle="Create and update with Groq. The first two uses are free, then a plan."
      actions={
        <Link
          href="/subscriptions"
          className="rounded-xl border border-atelier px-3 py-1.5 text-xs text-muted-atelier hover:border-champagne/40 hover:text-pearl"
        >
          {usageLabel}
        </Link>
      }
    >
      {!configured && (
        <div className="mb-6 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-pearl">
          Agents is not configured on the API yet. An admin needs to set{" "}
          <code className="text-champagne">GROQ_API_KEY</code> from Groq on the
          server.
        </div>
      )}

      {locked && (
        <div className="mb-6 rounded-2xl border border-champagne/30 bg-champagne/10 px-4 py-3 text-sm text-pearl">
          The two free AI uses are finished.{" "}
          <Link href="/subscriptions" className="text-champagne underline-offset-2 hover:underline">
            Choose Silver, Platinum, or Radiant
          </Link>{" "}
          to keep going. Silver stays on the in-house scorer. Radiant unlocks this agent.
        </div>
      )}

      <div className="mb-4 grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <label className="min-w-0 space-y-1.5">
          <span className="text-[11px] uppercase tracking-[0.2em] text-muted-atelier">
            Project context
          </span>
          <select
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="h-11 w-full rounded-xl border border-atelier bg-surface-raised px-3 text-sm text-pearl focus:border-champagne focus:outline-none"
          >
            <option value="">None</option>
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
              <p className="font-display text-xl text-pearl">Creator coach</p>
              <p className="text-sm text-muted-atelier">
                Try “Write 5 hooks for this project” or “Rewrite my caption for
                TikTok using today’s trends.”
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
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        <form
          onSubmit={onSubmit}
          className="border-t border-atelier bg-canvas/40 p-3 sm:p-4"
        >
          {error && (
            <p className="mb-2 text-sm text-rose-300">{error}</p>
          )}
          <div className="flex gap-2">
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              rows={2}
              placeholder="Ask for hooks, captions, scripts…"
              className="min-h-[52px] flex-1 resize-none rounded-xl border border-atelier bg-surface-raised px-3 py-2.5 text-sm text-pearl placeholder:text-muted-atelier focus:border-champagne focus:outline-none"
              disabled={chatMutation.isPending || !configured || locked}
            />
            <Button
              type="submit"
              disabled={
                chatMutation.isPending || !message.trim() || !configured || locked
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
