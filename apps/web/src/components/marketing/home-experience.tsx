"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { ArrowUpRight, Clapperboard, Sparkles, Target, TrendingUp } from "lucide-react";

const LANES = [
  {
    id: "create",
    icon: Clapperboard,
    title: "Create",
    copy: "Cut clips, join them, add a song, or start a draft for your next post.",
    href: "/auth/register",
    cta: "Start creating",
  },
  {
    id: "update",
    icon: Sparkles,
    title: "Update",
    copy: "Get 2 free prompts at signup, refreshed every 28 days. Ask for a hook, caption, script, or next change.",
    href: "/auth/register",
    cta: "Update with AI",
  },
  {
    id: "predict",
    icon: Target,
    title: "Predict",
    copy: "Upload a video, image, or script. AI scores the hook, audience, timing, and trend fit.",
    href: "/auth/register",
    cta: "Predict a score",
  },
  {
    id: "scale",
    icon: TrendingUp,
    title: "Scale",
    copy: "See what people are watching and searching for, then plan the next posts.",
    href: "/auth/register",
    cta: "See trends",
  },
];

export function HomeExperience() {
  return (
    <section
      id="experience"
      className="relative border-t border-atelier bg-canvas px-4 py-24 sm:px-6 lg:px-8"
    >
      <div className="relative mx-auto max-w-7xl">
        <div className="max-w-2xl">
          <p className="font-display text-xs tracking-[0.28em] text-champagne uppercase">
            Inside the app
          </p>
          <h2 className="font-display mt-4 text-3xl font-semibold tracking-tight text-pearl sm:text-5xl">
            Sign in, then create, update, predict, and scale.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-muted-atelier sm:text-lg">
            Creating, editing, scoring, trends, and AI recommendations all live in your account.
          </p>
        </div>

        <div className="mt-14 grid gap-5 md:grid-cols-2">
          {LANES.map((lane, i) => {
            const Icon = lane.icon;
            return (
              <motion.div
                key={lane.id}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: "-40px" }}
                transition={{ delay: i * 0.08, duration: 0.5 }}
                className="group relative flex flex-col overflow-hidden rounded-2xl border border-atelier bg-surface p-6 transition-colors hover:border-champagne/35"
              >
                <span className="mb-6 flex h-11 w-11 items-center justify-center rounded-xl border border-atelier bg-canvas text-champagne">
                  <Icon className="h-5 w-5" />
                </span>
                <h3 className="font-display text-2xl text-pearl">{lane.title}</h3>
                <p className="mt-3 flex-1 text-sm leading-relaxed text-muted-atelier">
                  {lane.copy}
                </p>
                <Link
                  href={lane.href}
                  className="mt-8 inline-flex items-center gap-1.5 text-sm text-champagne transition-colors group-hover:text-champagne-bright"
                >
                  {lane.cta}
                  <ArrowUpRight className="h-4 w-4" />
                </Link>
              </motion.div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
