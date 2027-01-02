"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, type BillingCatalogue, type SubscriptionStatus } from "@/lib/api";
import { Button } from "@/components/ui/button";

function periodLabel(end: number | null | undefined): string {
  if (!end) return "the end of the week you already paid for";
  return new Date(end * 1000).toLocaleDateString("en-AU", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export function CancelPlan({
  billing,
  subscription,
}: {
  billing?: BillingCatalogue;
  subscription?: SubscriptionStatus;
}) {
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const manageReady = !!(billing?.manage ?? billing?.activation);
  const ending = !!subscription?.cancel_at_period_end;

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["subscription"] }),
      queryClient.invalidateQueries({ queryKey: ["billing"] }),
    ]);
  };

  const cancel = useMutation({
    mutationFn: () => api.cancelSubscription(),
    onSuccess: async (next) => {
      setConfirm(false);
      setError("");
      setMessage(`Renewal is cancelled. The paid plan stays until ${periodLabel(next.current_period_end)}.`);
      await refresh();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "The renewal couldn't be cancelled.");
    },
  });

  const resume = useMutation({
    mutationFn: () => api.resumeSubscription(),
    onSuccess: async () => {
      setError("");
      setMessage("The weekly renewal stays on.");
      await refresh();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "The renewal couldn't be kept.");
    },
  });

  const portal = useMutation({
    mutationFn: () => api.openBillingPortal(),
    onSuccess: ({ url }) => {
      window.location.assign(url);
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Stripe billing couldn't open.");
    },
  });

  return (
    <section className="mt-8 mb-6 rounded-[1.5rem] border border-atelier bg-surface/70 p-6">
      <p className="text-[11px] uppercase tracking-[0.2em] text-champagne">Cancel or manage</p>
      <h2 className="font-display mt-2 text-2xl text-pearl">Stop the weekly charge</h2>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-atelier">
        Paid plans renew each week on Stripe. Cancel the renewal in Swappy and the paid plan stays until{" "}
        {periodLabel(subscription?.current_period_end)}. Or open Stripe to cancel, change the card, or
        download invoices.
      </p>
      {ending && (
        <p className="mt-3 text-sm text-pearl">
          This plan is set to end on {periodLabel(subscription?.current_period_end)}.
        </p>
      )}
      {!manageReady && (
        <p className="mt-3 text-sm leading-relaxed text-muted-atelier">
          In-app cancel needs the Stripe secret on the server. Until that is connected, use the manage
          link in the Stripe receipt email, or ask the studio owner to cancel the subscription in Stripe.
        </p>
      )}
      {message && <p className="mt-3 text-sm text-pearl">{message}</p>}
      {error && <p className="mt-3 text-sm text-rose-300">{error}</p>}
      <div className="mt-5 flex flex-col gap-3 sm:flex-row">
        {ending ? (
          <Button
            variant="outline"
            disabled={!manageReady || resume.isPending}
            onClick={() => {
              setError("");
              resume.mutate();
            }}
          >
            Keep this plan
          </Button>
        ) : confirm ? (
          <>
            <Button
              disabled={!manageReady || cancel.isPending}
              onClick={() => {
                setError("");
                cancel.mutate();
              }}
            >
              Confirm cancel renewal
            </Button>
            <Button variant="outline" onClick={() => setConfirm(false)}>
              Keep paying
            </Button>
          </>
        ) : (
          <Button
            variant="outline"
            disabled={!manageReady}
            onClick={() => {
              setError("");
              setConfirm(true);
            }}
          >
            Cancel renewal in Swappy
          </Button>
        )}
        <Button
          variant="outline"
          disabled={!manageReady || portal.isPending}
          onClick={() => {
            setError("");
            portal.mutate();
          }}
        >
          Manage or cancel on Stripe
        </Button>
      </div>
    </section>
  );
}
