import type { Metadata } from "next";
import { AuthGuard } from "@/components/auth-guard";
import { Library } from "@/features/studio/library";

export const metadata: Metadata = { title: "Studio", robots: { index: false } };

export default function StudioPage() {
  return (
    <AuthGuard>
      <Library />
    </AuthGuard>
  );
}
