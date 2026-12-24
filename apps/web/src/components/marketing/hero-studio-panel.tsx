const STEPS = [
  { label: "Create", detail: "Start the draft" },
  { label: "Update", detail: "Use the notes" },
  { label: "Predict", detail: "Read the score" },
  { label: "Scale", detail: "Keep what works" },
] as const;

export function HeroStudioPanel({ compact = false }: { compact?: boolean }) {
  return (
    <div
      className={`hero-studio-panel relative ${compact ? "w-full" : "h-full w-full"}`}
      aria-hidden
    >
      <div
        className={`relative mx-auto ${
          compact
            ? "w-full"
            : "flex h-full max-w-md items-center justify-end px-4 lg:max-w-lg lg:px-8"
        }`}
      >
        <div className="hero-studio-card relative w-full overflow-hidden rounded-[28px] border border-[#e0d6c8]/15 bg-[#121214]/90 p-5 shadow-[0_30px_80px_rgba(0,0,0,0.45)] sm:p-6">
          <div className="pointer-events-none absolute -right-10 -top-12 h-40 w-40 rounded-full bg-[#5b8fa8]/20 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-16 left-8 h-36 w-36 rounded-full bg-[#c4b8a5]/15 blur-3xl" />

          <div className="relative flex items-start justify-between gap-4">
            <div>
              <p className="text-[11px] font-medium tracking-[0.22em] text-champagne uppercase">
                Studio preview
              </p>
              <p className="font-display mt-2 text-xl font-semibold text-pearl sm:text-2xl">
                Morning routine reel
              </p>
              <p className="mt-1 text-sm text-muted-atelier">
                Draft ready for a score and a tighter hook.
              </p>
            </div>
            <div className="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-full border border-[#c4b8a5]/35 bg-[#070708]/70">
              <span className="font-display text-xl font-semibold text-pearl">86</span>
              <span className="text-[10px] tracking-wide text-muted-atelier uppercase">
                Score
              </span>
            </div>
          </div>

          <div className="relative mt-5 grid grid-cols-2 gap-2">
            {STEPS.map((step) => (
              <div
                key={step.label}
                className="rounded-2xl border border-white/5 bg-white/[0.03] px-3 py-3"
              >
                <p className="text-sm font-medium text-pearl">{step.label}</p>
                <p className="mt-0.5 text-xs text-muted-atelier">{step.detail}</p>
              </div>
            ))}
          </div>

          <div className="relative mt-4 rounded-2xl border border-[#5b8fa8]/25 bg-[#5b8fa8]/10 px-4 py-3">
            <p className="text-[11px] font-medium tracking-[0.18em] text-[#9ec0d0] uppercase">
              Recommendation
            </p>
            <p className="mt-1 text-sm leading-relaxed text-pearl">
              Open with the result in the first second, then show the three steps.
            </p>
          </div>

          <div className="relative mt-3 flex items-center justify-between rounded-2xl border border-white/5 bg-white/[0.03] px-4 py-3">
            <div>
              <p className="text-sm font-medium text-pearl">Short tutorials</p>
              <p className="text-xs text-muted-atelier">Rising this week</p>
            </div>
            <span className="rounded-full bg-[#6f9b7a]/20 px-2.5 py-1 text-xs font-medium text-[#b7d4be]">
              +42%
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
