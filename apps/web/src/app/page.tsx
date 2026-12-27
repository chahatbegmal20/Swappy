import type { Metadata } from "next";
import { HomePage } from "@/components/marketing/home-page";
import { DEFAULT_DESCRIPTION, SITE_NAME } from "@/lib/seo";

export const metadata: Metadata = {
  title: `${SITE_NAME} — Create, update, predict and scale your content`,
  description: DEFAULT_DESCRIPTION,
  keywords: [
    "Swappy Studio",
    "Swappy",
    "swappystudio",
    "AI app for content creators",
    "reel editor",
    "short video editor",
    "AI for content creators",
    "virality prediction",
  ],
  alternates: { canonical: "/" },
};

export default function Page() {
  return <HomePage />;
}
