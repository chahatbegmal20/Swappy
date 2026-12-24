"use client";

import { PlaygroundProduct } from "@/components/marketing/playground-product";
import { PlaygroundReel } from "@/components/marketing/playground-reel";
import { PlaygroundAgents } from "@/components/marketing/playground-agents";

export function HomeExplore() {
  return (
    <section
      id="explore"
      className="relative border-t border-atelier bg-canvas px-4 py-24 sm:px-6 lg:px-8"
    >
      <div className="atelier-grain absolute inset-0" />
      <div className="relative mx-auto max-w-7xl">
        <div className="max-w-2xl">
          <p className="font-display text-xs tracking-[0.28em] text-champagne uppercase">
            What you can do
          </p>
          <h2 className="font-display mt-4 text-3xl font-semibold tracking-tight text-pearl sm:text-5xl">
            Score, edit, and plan with AI.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-muted-atelier sm:text-lg">
            These samples show the idea. The real tools open after you sign in:
            score a draft, cut a reel, and ask the AI for the next change.
          </p>
        </div>

        <div className="mt-16 grid gap-20 lg:gap-28">
          <PlaygroundProduct />
          <PlaygroundReel />
          <PlaygroundAgents />
        </div>
      </div>
    </section>
  );
}
