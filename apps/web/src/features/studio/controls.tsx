"use client";

import { useId, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export const FIELD =
  "w-full rounded-lg border border-atelier bg-surface px-3 py-2 text-sm text-pearl focus:border-champagne/50 focus:outline-none focus:ring-2 focus:ring-champagne/20 disabled:opacity-50";

export const words = (id: string) => {
  const text = id.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;

export function Panel({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-atelier bg-surface/60 p-4">
      <h3 className="font-display text-lg text-pearl">{title}</h3>
      {hint && <p className="mt-1 text-xs leading-relaxed text-muted-atelier">{hint}</p>}
      <div className="mt-4 space-y-4">{children}</div>
    </section>
  );
}

export function Select({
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
  onChange: (value: string) => void;
  disabled?: boolean;
  hint?: string;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-xs text-muted-atelier">
        {label}
      </label>
      <select id={id} className={FIELD} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
      {hint && <p className="mt-1 text-xs text-muted-atelier">{hint}</p>}
    </div>
  );
}

/** Saves once, when the user lets go, so dragging doesn't create a version per pixel. */
export function Slider(props: SliderProps) {
  // Starts again from the saved value whenever that changes.
  return <SliderInput key={props.value} {...props} />;
}

interface SliderProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  disabled?: boolean;
  onCommit: (value: number) => void;
}

function SliderInput({ label, value, min, max, step = 0.05, unit = "", disabled, onCommit }: SliderProps) {
  const id = useId();
  const [draft, setDraft] = useState(value);
  const commit = () => {
    if (Math.abs(draft - value) > step / 2) onCommit(draft);
  };
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-muted-atelier">
        <label htmlFor={id}>{label}</label>
        <span className="tabular-nums text-pearl">
          {Number(draft.toFixed(2))}
          {unit}
        </span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={draft}
        disabled={disabled}
        onChange={(e) => setDraft(Number(e.target.value))}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
        className="w-full accent-[#c4b8a5] disabled:opacity-50"
      />
    </div>
  );
}

export function Toggle({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className={cn("flex items-start gap-2.5 text-sm text-pearl", disabled && "opacity-50")}>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 accent-[#c4b8a5]"
      />
      <span>{label}</span>
    </label>
  );
}

export function Progress({ value, label }: { value: number; label: string }) {
  const percent = Math.round(value * 100);
  return (
    <div role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className="mb-1.5 flex justify-between gap-3 text-xs text-muted-atelier">
        <span className="truncate">{label}</span>
        <span className="tabular-nums">{percent}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-raised">
        <div className="h-full rounded-full bg-[#c4b8a5] transition-[width]" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}
