export type CapabilityStatus = "available" | "in_development" | "coming_soon";

export interface Capability {
  id: string;
  title: string;
  description: string;
  status: CapabilityStatus;
  href?: string;
}

export const STATUS_LABEL: Record<CapabilityStatus, string> = {
  available: "Available",
  in_development: "In development",
  coming_soon: "Coming soon",
};

/** Honest inventory — only mark available what the product ships today. */
export const CAPABILITIES: Capability[] = [
  {
    id: "intelligence",
    title: "AI draft scores",
    description:
      "Score a draft for hook strength, audience fit, trend match, and timing before you publish.",
    status: "available",
    href: "/studio?start=analyse",
  },
  {
    id: "trends",
    title: "Trend check",
    description:
      "See rising topics so the next post matches what people already care about.",
    status: "available",
    href: "/trends",
  },
  {
    id: "multimodal",
    title: "Multimodal draft analysis",
    description:
      "Bring video, audio, thumbnails, and scripts into one intelligence pass.",
    status: "available",
    href: "/studio?start=analyse",
  },
  {
    id: "studio",
    title: "Creator studio workspace",
    description:
      "Projects, uploads, and scores in one dark workspace built for shipping content.",
    status: "available",
    href: "/dashboard",
  },
  {
    id: "agents",
    title: "AI recommendations and edits",
    description:
      "Ask AI for a hook, caption, script, or the next change to a draft.",
    status: "available",
    href: "/studio?start=help",
  },
  {
    id: "studio-make",
    title: "Prompt-driven Studio",
    description:
      "Describe a video or photo, upload your own files, and change the result in plain language.",
    status: "available",
    href: "/studio",
  },
  {
    id: "editor",
    title: "Reel editor",
    description:
      "Cut clips, join them, add a song, and download a short video.",
    status: "available",
    href: "/studio?start=upload",
  },
  {
    id: "mcp-edit",
    title: "Guided editing",
    description:
      "Use the score and AI notes to decide what to change before you publish.",
    status: "available",
    href: "/studio?start=upload",
  },
  {
    id: "campaigns",
    title: "Plan the next posts",
    description:
      "Use trends and AI notes to choose the next topic and format.",
    status: "available",
    href: "/trends",
  },
];
