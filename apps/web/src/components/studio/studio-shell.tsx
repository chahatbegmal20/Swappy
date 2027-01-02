"use client";

import { cn } from "@/lib/utils";

export function StudioShell({
  children,
  title,
  subtitle,
  actions,
  bare,
}: {
  children: React.ReactNode;
  title: string;
  bare?: boolean;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="min-h-[calc(100vh-4rem)] bg-canvas">
      <div className="relative mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8">
        <header className={cn("mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", bare && "hidden")}>
          <div>
            <h1 className="font-display text-3xl font-semibold tracking-tight text-pearl sm:text-4xl">{title}</h1>
            {subtitle && <p className="mt-2 max-w-xl text-sm text-muted-atelier sm:text-base">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
        {children}
      </div>
    </div>
  );
}
