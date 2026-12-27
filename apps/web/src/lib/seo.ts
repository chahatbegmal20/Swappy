/** Canonical public site URL (custom domain when you buy one, else Vercel). */
export function getSiteUrl(): string {
  const fromEnv =
    process.env.NEXT_PUBLIC_SITE_URL?.trim() ||
    process.env.VERCEL_PROJECT_PRODUCTION_URL?.trim();

  if (fromEnv) {
    const withProtocol = fromEnv.startsWith("http")
      ? fromEnv
      : `https://${fromEnv}`;
    return withProtocol.replace(/\/$/, "");
  }

  return "https://www.swappystudio.com";
}

export const SITE_NAME = "Swappy Studio";
export const SITE_TAGLINE = "Create, update, predict and scale your content";

export const DEFAULT_DESCRIPTION =
  "Swappy Studio is an AI app for content creators at swappystudio.com. " +
  "Create, update, predict, and scale your content using AI and recommendations.";

export const DEFAULT_KEYWORDS = [
  "Swappy Studio",
  "Swappy",
  "swappystudio",
  "swappystudio.com",
  "AI app for content creators",
  "Create update predict and scale content",
  "AI for content creators",
  "reel editor",
  "short video editor",
  "Swappy AI",
  "score a draft before posting",
  "content creator AI",
  "virality prediction tool",
];
