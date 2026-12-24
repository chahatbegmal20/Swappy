import Link from "next/link";

export function HomeFooter() {
  return (
    <footer className="border-t border-atelier px-4 py-12 text-center sm:px-6">
      <p className="font-display text-sm tracking-[0.2em] text-champagne uppercase">
        Swappy Studio
      </p>
      <p className="mt-3 text-sm text-muted-atelier">
        An AI app for content creators. Score drafts, edit reels, and plan the next post.
      </p>
      <p className="mt-6 flex flex-wrap justify-center gap-4 text-sm text-muted-atelier">
        <Link href="/subscriptions" className="hover:text-pearl">
          Plans
        </Link>
        <Link href="/#how-it-works" className="hover:text-pearl">
          How it works
        </Link>
        <Link href="/auth/register" className="hover:text-pearl">
          Start free
        </Link>
        <Link href="/terms" className="hover:text-pearl">
          Terms
        </Link>
        <Link href="/privacy" className="hover:text-pearl">
          Privacy
        </Link>
      </p>
      <p className="mt-8 text-xs text-muted-atelier/80">
        © {new Date().getFullYear()} Swappy Studio. All rights reserved.
      </p>
    </footer>
  );
}
