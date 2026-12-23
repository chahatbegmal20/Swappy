import type { ReactNode } from "react";
import Link from "next/link";

export function LegalPage({
  title,
  updated,
  children,
}: {
  title: string;
  updated: string;
  children: ReactNode;
}) {
  return (
    <article className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
      <p className="font-display text-xs tracking-[0.28em] text-champagne uppercase">
        Swappy Studio
      </p>
      <h1 className="mt-3 font-display text-4xl font-semibold text-pearl">{title}</h1>
      <p className="mt-3 text-sm text-muted-atelier">Last updated {updated}</p>
      <div className="mt-8 space-y-8 text-sm leading-relaxed text-muted-atelier [&_h2]:font-display [&_h2]:text-xl [&_h2]:font-semibold [&_h2]:text-pearl [&_p]:mt-3 [&_ul]:mt-3 [&_ul]:list-disc [&_ul]:space-y-2 [&_ul]:pl-5">
        {children}
      </div>
      <p className="mt-10 flex flex-wrap gap-4 text-sm">
        <Link href="/terms" className="text-champagne hover:text-champagne-bright">
          Terms of Service
        </Link>
        <Link href="/privacy" className="text-champagne hover:text-champagne-bright">
          Privacy Policy
        </Link>
        <Link href="/" className="text-champagne hover:text-champagne-bright">
          Home
        </Link>
      </p>
    </article>
  );
}
