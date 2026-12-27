"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { ArrowRight } from "lucide-react";
import { HeroStudioPanel } from "@/components/marketing/hero-studio-panel";
import { useAuthStore } from "@/lib/store";

export function HomeHero() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const studioHref = isAuthenticated ? "/dashboard" : "/auth/register";

  return (
    <section className="relative isolate min-h-[100svh] overflow-hidden bg-canvas">
      {/* Full-bleed visual plane */}
      <div className="absolute inset-0 z-0">
        <div
          className="absolute inset-0"
          style={{
            background:
              "radial-gradient(ellipse 90% 70% at 70% 45%, rgba(91,143,168,0.18) 0%, transparent 55%), radial-gradient(ellipse 60% 50% at 20% 20%, rgba(196,184,165,0.12) 0%, transparent 50%), linear-gradient(180deg, #0c0c0e 0%, #070708 55%, #070708 100%)",
          }}
        />
        <div className="atelier-vignette absolute inset-0" />
        <div className="atelier-grain absolute inset-0" />
        <div className="absolute inset-y-0 right-0 hidden w-[44%] md:block lg:w-[42%]">
          <HeroStudioPanel />
        </div>
      </div>

      <div className="relative z-10 mx-auto flex min-h-[100svh] max-w-7xl flex-col justify-end px-4 pb-16 pt-28 sm:px-6 sm:pb-20 lg:justify-center lg:px-8 lg:pb-24 lg:pt-24">
        <div className="max-w-lg lg:max-w-xl">
          <motion.p
            initial={false}
            animate={{ opacity: 1, y: 0 }}
            className="font-display text-sm font-medium tracking-[0.28em] text-champagne uppercase sm:text-base"
          >
            AI app for content creators
          </motion.p>

          <motion.h1
            initial={false}
            animate={{ opacity: 1, y: 0 }}
            className="font-display mt-5 max-w-xl text-[clamp(1.9rem,4.4vw,3.5rem)] leading-[1.05] font-semibold tracking-tight text-pearl"
          >
            Create, update, predict
            <br />
            and scale your content
            <span className="hidden sm:inline"> using</span>
            <br />
            <span className="gradient-text">
              <span className="sm:hidden">using </span>
              AI and recommendations.
            </span>
          </motion.h1>

          <motion.p
            initial={false}
            animate={{ opacity: 1, y: 0 }}
            className="mt-6 max-w-lg text-base leading-relaxed text-muted-atelier sm:text-lg"
          >
            Swappy Studio is an AI app for content creators. Create a post,
            update it with recommendations, predict how it will perform, and
            scale what works.
          </motion.p>

          <motion.div
            initial={false}
            animate={{ opacity: 1, y: 0 }}
            className="mt-10 flex flex-wrap items-center gap-3"
          >
            <Link
              href={studioHref}
              className="cta-primary inline-flex items-center gap-2 rounded-xl px-7 py-3.5 text-sm font-semibold tracking-wide"
            >
              {isAuthenticated ? "Open the app" : "Start free"}
              <ArrowRight className="h-4 w-4" />
            </Link>
            <a
              href="#how-it-works"
              className="cta-ghost inline-flex items-center gap-2 rounded-xl px-7 py-3.5 text-sm font-medium tracking-wide"
            >
              See how it works
            </a>
          </motion.div>

          <div className="mt-10 md:hidden">
            <HeroStudioPanel compact />
          </div>
        </div>
      </div>
    </section>
  );
}
