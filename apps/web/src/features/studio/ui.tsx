"use client";

import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Loader2, X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Basis } from "./types";

export function Btn({
  tone,
  size,
  icon,
  loading,
  className,
  children,
  disabled,
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: "primary" | "ghost" | "danger"; size?: "sm" | "lg"; icon?: boolean; loading?: boolean }) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={cn("st-btn", tone && `st-btn--${tone}`, size && `st-btn--${size}`, icon && "st-icon", className)}
      {...rest}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Field({ label, hint, children, id }: { label: string; hint?: string; children: ReactNode; id?: string }) {
  return (
    <div>
      <label htmlFor={id} className="st-label">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1 text-[11.5px] leading-snug text-[var(--st-mute)]">{hint}</p>}
    </div>
  );
}

export function Pick({
  label,
  value,
  options,
  onChange,
  disabled,
  hint,
}: {
  label: string;
  value: string;
  options: { id: string; label: string }[];
  onChange: (v: string) => void;
  disabled?: boolean;
  hint?: string;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} id={id}>
      <select id={id} className="st-input" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

export function Text({
  label,
  value,
  onChange,
  placeholder,
  max = 200,
  rows,
  hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  max?: number;
  rows?: number;
  hint?: string;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} id={id}>
      {rows ? (
        <textarea id={id} className="st-input resize-none" rows={rows} maxLength={max} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <input id={id} className="st-input" maxLength={max} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      )}
    </Field>
  );
}

/** A range that reports live while dragging and saves once on release. */
export function Range(props: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  format?: (v: number) => string;
  disabled?: boolean;
  onLive?: (v: number) => void;
  onCommit: (v: number) => void;
}) {
  return <RangeInput key={props.value} {...props} />;
}

function RangeInput({ label, value, min, max, step = 0.05, format, disabled, onLive, onCommit }: Parameters<typeof Range>[0]) {
  const id = useId();
  const [draft, setDraft] = useState(value);
  const sent = useRef(value);
  const commit = () => {
    if (Math.abs(draft - sent.current) > step / 2) {
      sent.current = draft;
      onCommit(draft);
    }
  };
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between">
        <label htmlFor={id} className="st-label !mb-0">
          {label}
        </label>
        <span className="st-mono text-xs text-[var(--st-ink)]">{format ? format(draft) : Number(draft.toFixed(2))}</span>
      </div>
      <input
        id={id}
        type="range"
        className="st-range"
        min={min}
        max={max}
        step={step}
        value={draft}
        disabled={disabled}
        onChange={(e) => {
          const v = Number(e.target.value);
          setDraft(v);
          onLive?.(v);
        }}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
      />
    </div>
  );
}

export function Switch({ label, checked, onChange, disabled }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className={cn("flex cursor-pointer items-start gap-2.5 text-[13px] text-[var(--st-soft)]", disabled && "opacity-50")}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 h-4 w-4 shrink-0 accent-[#e0d6c8]" />
      <span>{label}</span>
    </label>
  );
}

export function Group({ title, action, children }: { title?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="st-section space-y-3">
      {(title || action) && (
        <div className="flex items-center justify-between gap-2">
          {title && <h3 className="st-eyebrow">{title}</h3>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Chips({ label, value, options, onChange, disabled }: { label: string; value: string; options: { id: string; label: string }[]; onChange: (v: string) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button key={o.id} type="button" role="radio" aria-checked={value === o.id} disabled={disabled} className="st-chip" onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Bar({ value, label }: { value: number; label: string }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className="mb-1.5 flex justify-between gap-3 text-xs text-[var(--st-mute)]">
        <span className="truncate">{label}</span>
        <span className="st-mono">{pct}%</span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-[var(--st-raise)]">
        <div className="h-full rounded-full bg-[var(--st-accent)] transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

const BASIS: Record<Basis, [string, string]> = {
  measured: ["Measured", "st-tag--measured"],
  estimated: ["Estimate", ""],
  ai: ["AI view", "st-tag--ai"],
};
export function BasisTag({ basis }: { basis: Basis }) {
  const [text, tone] = BASIS[basis];
  return <span className={cn("st-tag", tone)}>{text}</span>;
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
      className={cn(
        "st st-fade m-auto max-h-[88dvh] w-[calc(100vw-24px)] overflow-hidden rounded-2xl border border-[var(--st-line-strong)] bg-[var(--st-panel)] p-0 backdrop:bg-black/70",
        wide ? "max-w-3xl" : "max-w-lg",
      )}
    >
      <div className="flex max-h-[88dvh] flex-col">
        <header className="flex items-center justify-between border-b border-[var(--st-line)] px-5 py-3.5">
          <h2 className="font-display text-base font-medium">{title}</h2>
          <Btn icon tone="ghost" size="sm" aria-label="Close" onClick={onClose}>
            <X className="h-4 w-4" />
          </Btn>
        </header>
        <div className="st-scroll min-h-0 flex-1 overflow-y-auto">{children}</div>
      </div>
    </dialog>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-5 py-10 text-center text-[13px] leading-relaxed text-[var(--st-mute)]">{children}</p>;
}

export const tc = (s: number) => {
  const v = Math.max(0, s);
  return `${Math.floor(v / 60)}:${String(Math.floor(v % 60)).padStart(2, "0")}`;
};
export const tcf = (s: number) => `${tc(s)}.${Math.floor((Math.max(0, s) % 1) * 10)}`;
/** Creators see tokens. One token is one tenth of a US cent of generation. */
export const TOKEN_USD = 0.001;
export const tokens = (usd: number) => Math.max(0, Math.round(usd / TOKEN_USD));
export const tokenLabel = (usd: number) => {
  const n = tokens(usd);
  return `${n} ${n === 1 ? "token" : "tokens"}`;
};
export const nice = (id: string) => {
  const t = id.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};
export const opts = (ids: string[]) => ids.map((id) => ({ id, label: nice(id) }));

/** Server timestamps are UTC even when they arrive without a zone. */
export function when(iso: string) {
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  return d.toLocaleDateString("en-AU", { day: "numeric", month: "short", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
