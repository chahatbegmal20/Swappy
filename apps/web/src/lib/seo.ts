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
export const SITE_TAGLINE = "content creator market app and reel editor";

export const DEFAULT_DESCRIPTION =
  "Swappy Studio is a content creator market app at swappystudio.com. " +
  "Score drafts, read trends, and edit reels: cut, merge, and add songs to short videos.";

export const DEFAULT_KEYWORDS = [
  "Swappy Studio",
  "Swappy",
  "swappystudio",
  "swappystudio.com",
  "content creator market app",
  "creator market app",
  "reel editor",
  "short video editor",
  "Swappy AI",
  "creator market intelligence",
  "AI for content creators",
  "virality prediction tool",
];
