"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Upload,
  Plus,
  ArrowRight,
  Flame,
  Sparkles,
  ExternalLink,
  ArrowUpRight,
} from "lucide-react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

import { api, type TrendSignal } from "@/lib/api";
import {
  cn,
  formatScore,
  getScoreColor,
  getSignalTypeColor,
} from "@/lib/utils";
import {
  getTrendSourceLabel,
  getTrendSourceUrl,
} from "@/lib/trend-links";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { AuthGuard } from "@/components/auth-guard";
import { StudioShell } from "@/components/studio/studio-shell";
import { studio } from "@/features/studio/client";
import { when } from "@/features/studio/ui";
import type { ProjectRow } from "@/features/studio/types";

const STATUS: Record<ProjectRow["status"], string> = {
  empty: "Empty",
  draft: "Draft",
  needs_generation: "Needs generation",
  exported: "Exported",
};

export default function DashboardPage() {
  return (
    <AuthGuard>
      <DashboardContent />
    </AuthGuard>
  );
}

function DashboardContent() {
  const router = useRouter();
  const client = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  async function newProject() {
    setCreating(true);
    setCreateError("");
    try {
      const { project } = await studio.create("economy");
      void client.invalidateQueries({ queryKey: ["studio-projects"] });
      router.push(`/studio/${project.id}`);
    } catch (e) {
      setCreateError(e instanceof Error ? e.message : "The project couldn't be started.");
      setCreating(false);
    }
  }

  const studioProjects = useQuery({
    queryKey: ["studio-projects"],
    queryFn: studio.list,
  });
  const rows = studioProjects.data ?? [];

  const { data: dashboard } = useQuery({
    queryKey: ["creator-dashboard"],
    queryFn: () => api.getCreatorDashboard(),
  });

  const { data: projects } = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.getProjects(),
  });

  const { data: market } = useQuery({
    queryKey: ["market-overview"],
    queryFn: () => api.getMarketOverview(),
  });


  const chartData =
    dashboard?.recent_scores
      ?.slice()
      .sort(
        (a, b) =>
          new Date(a.scored_at).getTime() - new Date(b.scored_at).getTime(),
      )
      .map((s) => ({
        date: new Date(s.scored_at).toLocaleDateString("en-US", {
          month: "short",
          day: "numeric",
        }),
        score: Math.round(s.overall_viability * 100),
      })) ?? [];

  const hotTrends = market?.hot_trends?.slice(0, 8) ?? [];
  const emergingTrends = market?.emerging_trends?.slice(0, 6) ?? [];

  return (
    <StudioShell
      title="Home"
      subtitle="Create, update, predict, and scale your content with AI and recommendations."
      actions={
        <>
          <Button variant="outline" onClick={() => router.push("/studio?start=analyse")}>
            <Upload className="h-4 w-4" />
            Analyse a draft
          </Button>
          <Button onClick={newProject} disabled={creating}>
            <Plus className="h-4 w-4" />
            New project
          </Button>
        </>
      }
    >
      {createError && (
        <p role="alert" className="mb-6 text-sm text-[#e0a0a0]">{createError}</p>
      )}

      {/* Atelier hero strip — not a card row */}
      <section className="relative mb-10 overflow-hidden rounded-[1.75rem] border border-atelier bg-surface">
        <div className="atelier-grain absolute inset-0" aria-hidden />
        <div
          className="pointer-events-none absolute -right-16 -top-24 h-72 w-72 rounded-full opacity-40"
          style={{
            background:
              "radial-gradient(circle, rgba(196,184,165,0.22), transparent 68%)",
          }}
          aria-hidden
        />
        <div className="relative grid gap-8 p-6 sm:p-8 lg:grid-cols-[1.4fr_1fr] lg:p-10">
          <div>
            <p className="font-display text-[11px] tracking-[0.32em] text-champagne uppercase">
              Your workspace
            </p>
            <h2 className="font-display mt-3 max-w-lg text-3xl leading-tight text-pearl sm:text-4xl">
              Create, update, predict,{" "}
              <span className="gradient-text">and scale</span>
            </h2>
            <p className="mt-3 max-w-md text-sm leading-relaxed text-muted-atelier">
              Create, edit and analyse in Studio, apply AI recommendations,
              and use trends to plan what comes next.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/studio"
                className="cta-primary inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold"
              >
                Open Studio
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/trends"
                className="cta-ghost inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm"
              >
                Check trends
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-atelier bg-atelier">
            <Metric
              label="Projects"
              value={studioProjects.isLoading ? "—" : String(rows.length)}
            />
            <Metric
              label="Drafts"
              value={studioProjects.isLoading ? "—" : String(rows.filter((p) => p.status === "draft").length)}
            />
            <Metric
              label="To generate"
              value={studioProjects.isLoading ? "—" : String(rows.filter((p) => p.status === "needs_generation").length)}
            />
            <Metric
              label="Exported"
              value={studioProjects.isLoading ? "—" : String(rows.filter((p) => p.status === "exported").length)}
            />
          </div>
        </div>
      </section>

      <section aria-labelledby="studio-shortcuts" className="mb-10">
        <h3 id="studio-shortcuts" className="font-display mb-3 text-[10px] tracking-[0.28em] text-champagne uppercase">
          In Studio
        </h3>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Lane title="Create" body="Describe a video or photo and Studio plans it for you." href="/studio" live />
          <Lane title="Edit" body="Cut, caption and add music to your own footage." href="/studio?start=upload" live />
          <Lane title="Analyse" body="Check a draft and get changes you can apply." href="/studio?start=analyse" live />
          <Lane title="AI Help" body="Ask for hooks, captions, ideas or edits." href="/studio?start=help" live />
        </div>
      </section>

      <div className="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,1.55fr)_minmax(280px,0.9fr)]">
        <div className="min-w-0 space-y-10">
          <section>
            <div className="mb-4 flex items-end justify-between gap-3">
              <div>
                <p className="font-display text-[10px] tracking-[0.28em] text-champagne uppercase">
                  Your drafts
                </p>
                <h3 className="font-display mt-1 text-2xl text-pearl">
                  Recent projects
                </h3>
              </div>
              <Button size="sm" onClick={newProject} disabled={creating}>
                <Plus className="h-4 w-4" />
                New
              </Button>
            </div>

            {studioProjects.isLoading ? (
              <p className="py-10 text-center text-sm text-muted-atelier">Loading your projects…</p>
            ) : studioProjects.error ? (
              <div role="alert" className="flex items-center gap-3 text-sm text-muted-atelier">
                Your projects couldn&apos;t be loaded.
                <Button size="sm" variant="outline" onClick={() => studioProjects.refetch()}>Try again</Button>
              </div>
            ) : !rows.length ? (
              <div className="rounded-2xl border border-dashed border-atelier px-6 py-14 text-center">
                <p className="font-display text-lg text-pearl">No projects yet</p>
                <p className="mt-2 text-sm text-muted-atelier">
                  Start a project in Studio to create, edit or analyse content.
                </p>
                <Button className="mt-5" onClick={newProject} disabled={creating}>
                  Create project
                </Button>
              </div>
            ) : (
              <ul className="divide-y divide-[color:var(--border)] rounded-2xl border border-atelier bg-surface/60">
                {rows.slice(0, 8).map((project) => (
                  <li key={project.id}>
                    <Link
                      href={`/studio/${project.id}`}
                      className="group flex items-center gap-4 px-5 py-4 transition-colors hover:bg-champagne/[0.04]"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h4 className="font-display truncate text-base text-pearl group-hover:text-champagne">
                            {project.title}
                          </h4>
                          <Badge variant={project.status === "exported" ? "success" : "default"}>
                            {STATUS[project.status]}
                          </Badge>
                        </div>
                        <p className="mt-1 text-[11px] text-muted-atelier">
                          {[project.output && project.output[0].toUpperCase() + project.output.slice(1), when(project.updated_at)].filter(Boolean).join(" · ")}
                        </p>
                      </div>
                      <ArrowUpRight className="h-4 w-4 shrink-0 text-muted-atelier transition-colors group-hover:text-champagne" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {!!projects?.length && (
          <section>
            <p className="font-display text-[10px] tracking-[0.28em] text-champagne uppercase">
              Archive
            </p>
            <h3 className="font-display mt-1 mb-4 text-2xl text-pearl">
              Earlier scored drafts
            </h3>
            {(
              <ul className="divide-y divide-[color:var(--border)] rounded-2xl border border-atelier bg-surface/60">
                {projects.slice(0, 8).map((project, idx) => {
                  const recentScore =
                    dashboard?.recent_scores?.find(
                      (s) => s.project_id === project.id,
                    ) ??
                    (idx === 0 ? dashboard?.recent_scores?.[0] : undefined);
                  return (
                    <li key={project.id}>
                      <Link
                        href={`/project/${project.id}`}
                        className="group flex items-center gap-4 px-5 py-4 transition-colors hover:bg-champagne/[0.04]"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="font-display text-base text-pearl group-hover:text-champagne">
                              {project.name}
                            </h4>
                            <Badge
                              variant={recentScore ? "success" : "default"}
                            >
                              {recentScore ? "Scored" : "Pending"}
                            </Badge>
                          </div>
                          {project.description && (
                            <p className="mt-1 line-clamp-1 text-sm text-muted-atelier">
                              {project.description}
                            </p>
                          )}
                          <p className="mt-1 text-[11px] text-muted-atelier">
                            {new Date(project.created_at).toLocaleDateString()}
                            {project.target_platform
                              ? ` · ${project.target_platform}`
                              : ""}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-3">
                          {recentScore && (
                            <span
                              className={cn(
                                "font-display text-xl tabular-nums",
                                getScoreColor(recentScore.overall_viability),
                              )}
                            >
                              {formatScore(recentScore.overall_viability)}%
                            </span>
                          )}
                          <ArrowUpRight className="h-4 w-4 text-muted-atelier transition-colors group-hover:text-champagne" />
                        </div>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
          )}

          {chartData.length > 0 && (
          <section>
            <p className="font-display text-[10px] tracking-[0.28em] text-champagne uppercase">
              Progress
            </p>
            <h3 className="font-display mt-1 mb-4 text-2xl text-pearl">
              Score history
            </h3>
            <div className="rounded-2xl border border-atelier bg-surface/60 p-4 sm:p-6">
              {chartData.length < 2 ? (
                <p className="py-16 text-center text-sm text-muted-atelier">
                  Score history needs at least two earlier scored drafts.
                </p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={chartData}
                      margin={{ top: 5, right: 12, left: 0, bottom: 5 }}
                    >
                      <defs>
                        <linearGradient
                          id="scoreGradient"
                          x1="0"
                          y1="0"
                          x2="0"
                          y2="1"
                        >
                          <stop
                            offset="5%"
                            stopColor="#c4b8a5"
                            stopOpacity={0.45}
                          />
                          <stop
                            offset="95%"
                            stopColor="#c4b8a5"
                            stopOpacity={0}
                          />
                        </linearGradient>
                      </defs>
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="#2a2a2e"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="date"
                        tick={{ fill: "#9a958c", fontSize: 12 }}
                        axisLine={{ stroke: "#2a2a2e" }}
                        tickLine={false}
                      />
                      <YAxis
                        domain={[0, 100]}
                        tick={{ fill: "#9a958c", fontSize: 12 }}
                        axisLine={{ stroke: "#2a2a2e" }}
                        tickLine={false}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#121214",
                          border: "1px solid #2a2a2e",
                          borderRadius: 12,
                          color: "#f4f1ec",
                        }}
                        labelStyle={{ color: "#9a958c" }}
                        formatter={(value) => [`${value}%`, "Score"]}
                      />
                      <Area
                        type="monotone"
                        dataKey="score"
                        stroke="#c4b8a5"
                        strokeWidth={2}
                        fill="url(#scoreGradient)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </section>
          )}

          <section id="agents" className="rounded-2xl border border-atelier bg-surface/60 p-6 sm:p-8">
            <div className="flex flex-wrap items-center gap-3">
              <Sparkles className="h-5 w-5 text-champagne" />
              <h3 className="font-display text-2xl text-pearl">AI Help in Studio</h3>
              <Badge variant="success">Live</Badge>
            </div>
            <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted-atelier">
              Ask for edits, hooks, captions or feedback inside any Studio project.
              Free and Silver include 2 free prompts every 28 days. Higher plans
              add premium analysis and more capable models.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <Link
                href="/studio?start=help"
                className="inline-flex items-center gap-2 rounded-xl border border-champagne/40 bg-champagne/10 px-3 py-2 text-sm text-pearl transition hover:bg-champagne/15"
              >
                Open AI Help
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/subscriptions"
                className="inline-flex items-center gap-2 rounded-xl border border-atelier px-3 py-2 text-sm text-pearl transition hover:border-champagne/40"
              >
                View plans
              </Link>
            </div>
          </section>
        </div>

        {/* Radar column — external source links */}
        <aside className="space-y-8">
          <TrendPanel
            title="Hot trends"
            eyebrow="Live trends"
            icon={<Flame className="h-4 w-4 text-[#b45a5a]" />}
            trends={hotTrends}
            empty="No hot trends yet. Open Trends to refresh."
          />
          <TrendPanel
            title="Emerging"
            eyebrow="Rising"
            icon={<Sparkles className="h-4 w-4 text-[#6f9b7a]" />}
            trends={emergingTrends}
            empty="No emerging signals yet."
            signalFallback="emerging"
          />
          <Link
            href="/trends"
            className="flex items-center justify-between rounded-2xl border border-champagne/35 bg-champagne/10 px-5 py-4 text-sm font-medium text-pearl transition-colors hover:bg-champagne/15"
          >
            Open full radar
            <ArrowRight className="h-4 w-4 text-champagne" />
          </Link>
        </aside>
      </div>
    </StudioShell>
  );
}

function Metric({
  label,
  value,
  valueClass,
}: {
  label: string;
  value: string;
  valueClass?: string;
}) {
  return (
    <div className="bg-surface px-4 py-5 sm:px-5">
      <p className="text-[11px] tracking-[0.18em] text-muted-atelier uppercase">
        {label}
      </p>
      <p
        className={cn(
          "font-display mt-2 text-3xl tabular-nums tracking-tight",
          valueClass ?? "text-pearl",
        )}
      >
        {value}
      </p>
    </div>
  );
}

function Lane({
  title,
  body,
  href,
  live,
}: {
  title: string;
  body: string;
  href: string;
  live: boolean;
}) {
  return (
    <Link
      href={href}
      className="group rounded-2xl border border-atelier bg-surface/80 px-5 py-5 transition-all hover:border-champagne/40"
    >
      <div className="flex items-center justify-between gap-2">
        <p className="font-display text-xl text-pearl group-hover:text-champagne">
          {title}
        </p>
        <Badge variant={live ? "success" : "warning"}>
          {live ? "Live" : "Soon"}
        </Badge>
      </div>
      <p className="mt-2 text-sm text-muted-atelier">{body}</p>
    </Link>
  );
}

function TrendPanel({
  title,
  eyebrow,
  icon,
  trends,
  empty,
  signalFallback = "hot",
}: {
  title: string;
  eyebrow: string;
  icon: React.ReactNode;
  trends: TrendSignal[];
  empty: string;
  signalFallback?: string;
}) {
  return (
    <section>
      <div className="mb-3 flex items-center gap-2">
        {icon}
        <div>
          <p className="font-display text-[10px] tracking-[0.28em] text-champagne uppercase">
            {eyebrow}
          </p>
          <h3 className="font-display text-xl text-pearl">{title}</h3>
        </div>
      </div>
      {trends.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-atelier px-4 py-8 text-center text-sm text-muted-atelier">
          {empty}
        </p>
      ) : (
        <ul className="space-y-2">
          {trends.map((trend) => {
            const href = getTrendSourceUrl(trend);
            const label = getTrendSourceLabel(trend);
            return (
              <li key={`${trend.topic}-${trend.region}-${trend.source}`}>
                <a
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={label}
                  className="group flex items-start gap-3 rounded-xl border border-atelier bg-surface/70 px-3.5 py-3 transition-all hover:border-champagne/40 hover:bg-champagne/[0.06]"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium leading-snug text-pearl group-hover:text-champagne">
                      {trend.topic}
                    </p>
                    <p className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted-atelier">
                      <span className="inline-flex items-center gap-1 text-champagne/90">
                        <ExternalLink className="h-3 w-3" />
                        {label.replace("Open on ", "")}
                      </span>
                      {trend.region ? <span>· {trend.region}</span> : null}
                      <span>· +{Math.round(trend.velocity)}%</span>
                    </p>
                  </div>
                  <span
                    className={cn(
                      "mt-0.5 shrink-0 rounded-md border px-2 py-0.5 text-[10px] font-medium",
                      getSignalTypeColor(
                        trend.signal_type || signalFallback,
                      ),
                    )}
                  >
                    {trend.signal_type || signalFallback}
                  </span>
                </a>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
