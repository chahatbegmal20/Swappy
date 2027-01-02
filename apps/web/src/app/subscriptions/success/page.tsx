"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { api } from "@/lib/api";
import { AuthGuard } from "@/components/auth-guard";
import { StudioShell } from "@/components/studio/studio-shell";

export default function CheckoutSuccessPage() {
  return (
    <AuthGuard>
      <Suspense>
        <SuccessBody />
      </Suspense>
    </AuthGuard>
  );
}

function SuccessBody() {
  const params = useSearchParams();
  const sessionId = params.get("session_id") || "";
  const [message, setMessage] = useState("Confirming your payment…");

  useEffect(() => {
    let stop = false;
    (async () => {
      let confirmError = "";
      try {
        if (sessionId) await api.confirmCheckout(sessionId);
      } catch (err) {
        confirmError = err instanceof Error ? err.message : "The payment couldn't be confirmed yet.";
      }
      try {
        for (let i = 0; i < 8 && !stop; i++) {
          const sub = await api.getSubscription();
          if (sub.plan !== "free") {
            setMessage(`Your ${sub.plan} plan is on.`);
            return;
          }
          await new Promise((r) => setTimeout(r, 1500));
        }
        if (!stop) {
          setMessage(
            confirmError ||
              (sessionId
                ? "Payment received. The plan will turn on as soon as Stripe confirms it."
                : "No checkout session was returned. If you just paid, the plan turns on after Stripe confirms it."),
          );
        }
      } catch (err) {
        if (!stop) setMessage(err instanceof Error ? err.message : "The payment couldn't be confirmed yet.");
      }
    })();
    return () => {
      stop = true;
    };
  }, [sessionId]);

  return (
    <StudioShell title="Payment" subtitle="Stripe is confirming the subscription.">
      <p className="text-sm text-pearl">{message}</p>
      <Link href="/studio" className="mt-6 inline-block text-sm text-champagne underline-offset-2 hover:underline">
        Open Studio
      </Link>
    </StudioShell>
  );
}
