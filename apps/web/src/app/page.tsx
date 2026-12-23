import type { Metadata } from "next";
import { HomePage } from "@/components/marketing/home-page";
import { DEFAULT_DESCRIPTION, SITE_NAME } from "@/lib/seo";

export const metadata: Metadata = {
  title: `${SITE_NAME} — content creator market app and reel editor`,
  description: DEFAULT_DESCRIPTION,
  keywords: [
    "Swappy Studio",
    "Swappy",
    "swappystudio",
    "creator market app",
    "reel editor",
    "short video editor",
    "creator market intelligence",
    "virality prediction",
  ],
  alternates: { canonical: "/" },
};

export default function Page() {
  return <HomePage />;
}
