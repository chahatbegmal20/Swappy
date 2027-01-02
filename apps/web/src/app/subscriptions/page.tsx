"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Sparkles } from "lucide-react";

import { api } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import { StudioShell } from "@/components/studio/studio-shell";
import { CancelPlan } from "@/components/cancel-plan";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  PLANS,
  PLAN_COUNTRIES,
  countryByCode,
  formatPlanPrice,
  type PlanAudience,
  type PlanId,
} from "@/lib/plans";

export default function SubscriptionsPage() {
  return <SubscriptionsContent />;
}

function SubscriptionsContent() {
  const router = useRouter();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const [countryCode, setCountryCode] = useState<string | null>(null);
  const [audience, setAudience] = useState<PlanAudience>("individual");
  const [error, setError] = useState("");

  const subQuery = useQuery({
    queryKey: ["subscription"],
    queryFn: () => api.getSubscription(),
    enabled: isAuthenticated,
  });
  const billing = useQuery({
    queryKey: ["billing"],
    queryFn: () => api.getBilling(),
  });

  const country = countryByCode(countryCode || "AU");
  const currentPlan = subQuery.data?.plan || "free";
  const trialsLeft = subQuery.data?.trials_remaining;

  const checkout = useMutation({
    mutationFn: (plan: PlanId) => api.startCheckout({ plan, country: country.code }),
    onSuccess: ({ url }) => {
      window.location.assign(url);
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Checkout couldn't start.");
    },
  });

  return (
    <StudioShell
      title="Plans"
      subtitle="2 free prompts at signup, refreshed every 28 days. Prices are in Australian dollars, and Stripe takes the payment."
    >
      <section className="mb-8 overflow-hidden rounded-[1.75rem] border border-atelier bg-surface">
        <div className="grid gap-6 p-6 sm:p-8 lg:grid-cols-[minmax(0,1.1fr)_minmax(240px,0.7fr)] lg:items-end">
          <div>
            <p className="font-display text-[10px] tracking-[0.28em] text-champagne uppercase">
              Free trial
            </p>
            <h2 className="font-display mt-2 text-2xl text-pearl sm:text-3xl">
              {typeof trialsLeft === "number"
                ? `${trialsLeft} of 2 free prompts left in this 28-day period`
                : "2 free prompts, refreshed every 28 days"}
            </h2>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-atelier">
              A new account starts with 2 free prompts. They refresh every 28
              days. Paid plans are charged in Australian dollars on Stripe.
            </p>
          </div>
          <label className="space-y-1.5">
            <span className="text-[11px] uppercase tracking-[0.2em] text-muted-atelier">
              Country and currency
            </span>
            <select
              value={country.code}
              onChange={(e) => setCountryCode(e.target.value)}
              className="h-11 w-full rounded-xl border border-atelier bg-surface-raised px-3 text-sm text-pearl focus:border-champagne focus:outline-none"
            >
              {PLAN_COUNTRIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.name} · {c.currency}
                </option>
              ))}
            </select>
            <span className="block text-xs text-muted-atelier">
              Stripe charges the Australian dollar price shown on each plan.
            </span>
          </label>
        </div>
      </section>

      {error && <p className="mb-4 text-sm text-rose-300">{error}</p>}

      <div className="mb-5 inline-flex rounded-xl border border-atelier bg-surface p-1">
        {(
          [
            ["individual", "Individual"],
            ["business", "Business"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setAudience(id)}
            className={cn(
              "rounded-lg px-4 py-2 text-sm",
              audience === id ? "bg-champagne/15 text-pearl" : "text-muted-atelier hover:text-pearl",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div className={cn("grid gap-4", audience === "business" ? "lg:grid-cols-2" : "lg:grid-cols-3")}>
        {PLANS.filter((plan) => plan.audience === audience).map((plan) => {
          const active = currentPlan === plan.id;
          const offer = billing.data?.plans[plan.id];
          const payable = !!offer?.available;
          const featured = plan.id === "platinum" || plan.id === "radiant" || plan.id === "house";
          const price = offer
            ? `A$${offer.amount}`
            : formatPlanPrice(country, country.prices[plan.id]);
          return (
            <article
              key={plan.id}
              className={cn(
                "flex flex-col rounded-[1.5rem] border bg-surface/70 p-6",
                featured ? "border-champagne/50 bg-champagne/5" : "border-atelier",
                active && "ring-1 ring-champagne/40",
              )}
            >
              <div className="flex items-center justify-between gap-3">
                <p className="text-[11px] uppercase tracking-[0.2em] text-champagne">{plan.eyebrow}</p>
                {active && (
                  <span className="rounded-full border border-champagne/40 px-2 py-0.5 text-[10px] uppercase tracking-wider text-pearl">
                    Current
                  </span>
                )}
              </div>
              <h3 className="font-display mt-3 text-3xl text-pearl">{plan.name}</h3>
              <p className="mt-2 min-h-[4.5rem] text-sm leading-relaxed text-muted-atelier">{plan.summary}</p>
              <p className="font-display mt-4 text-4xl text-pearl">{price}</p>
              <p className="text-xs text-muted-atelier">{offer ? "per week, charged in Australian dollars" : "per week"}</p>
              <ul className="mt-5 flex-1 space-y-2.5">
                {plan.includes.map((item) => (
                  <li key={item} className="flex gap-2 text-sm text-pearl">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-champagne" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
              <Button
                className="mt-6 w-full"
                variant={featured ? "default" : "outline"}
                disabled={active || checkout.isPending || (!payable && isAuthenticated)}
                onClick={() => {
                  if (!isAuthenticated) {
                    router.push("/auth/login");
                    return;
                  }
                  if (!payable) {
                    setError("Checkout for this plan isn't connected yet.");
                    return;
                  }
                  setError("");
                  checkout.mutate(plan.id);
                }}
              >
                {active
                  ? "Current plan"
                  : payable
                    ? "Pay with Stripe"
                    : !isAuthenticated
                      ? `Sign in for ${plan.name}`
                      : "Checkout not connected"}
              </Button>
            </article>
          );
        })}
      </div>

      {isAuthenticated && (
        <CancelPlan billing={billing.data} subscription={subQuery.data} />
      )}

      <p className="mt-6 flex items-start gap-2 text-xs leading-relaxed text-muted-atelier">
        <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-champagne" />
        <span>
          Silver is A$9, Platinum is A$15 and Radiant is A$29 a week. Business is A$59 and Business Plus is A$99.
          Stripe takes the card payment. The plan turns on after Stripe confirms it.
          Platinum includes 20 videos a week and Radiant includes 40, counting updates.{" "}
          <Link href="/studio" className="text-pearl underline-offset-2 hover:underline">
            Open Studio
          </Link>
        </span>
      </p>
    </StudioShell>
  );
}
