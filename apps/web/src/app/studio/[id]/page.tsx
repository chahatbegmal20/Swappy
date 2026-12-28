import type { Metadata } from "next";
import { AuthGuard } from "@/components/auth-guard";
import { Workspace } from "@/features/studio/workspace";

export const metadata: Metadata = { title: "Studio", robots: { index: false } };

export default async function StudioProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <AuthGuard>
      <Workspace key={id} id={id} />
    </AuthGuard>
  );
}
