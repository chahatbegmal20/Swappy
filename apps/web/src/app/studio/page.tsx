import type { Metadata } from "next";
import { AuthGuard } from "@/components/auth-guard";
import { Library } from "@/features/studio/library";

export const metadata: Metadata = { title: "Studio", robots: { index: false } };

export default async function StudioPage({ searchParams }: { searchParams: Promise<{ start?: string | string[] }> }) {
  const { start } = await searchParams;
  const entry = typeof start === "string" ? start : undefined;
  return (
    <AuthGuard>
      <Library start={entry} />
    </AuthGuard>
  );
}
