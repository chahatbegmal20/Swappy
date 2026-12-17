export type PlanId = "silver" | "platinum" | "radiant";

export interface PlanCountry {
  code: string;
  name: string;
  currency: string;
  locale: string;
  creators: string;
  /** Monthly price in major units, already rounded for that market. */
  prices: Record<PlanId, number>;
}

export const PLANS: {
  id: PlanId;
  name: string;
  eyebrow: string;
  summary: string;
  includes: string[];
}[] = [
  {
    id: "silver",
    name: "Silver",
    eyebrow: "In-house model",
    summary:
      "Swappy’s own XGBoost scorer. Recommendations come from the studio model, not a live AI call.",
    includes: [
      "Trend, audience, timing, and viability scores",
      "Recommendations written from the in-house model",
      "No Groq generation after the 2 free AI uses",
    ],
  },
  {
    id: "platinum",
    name: "Platinum",
    eyebrow: "AI recommendations",
    summary:
      "A real AI pass over the project you pick, with a personalised recommendation on that content.",
    includes: [
      "Everything in Silver",
      "Groq reads the project score, audience, and radar",
      "Personalised recommendation and one next move",
      "20 AI recommendations a day",
    ],
  },
  {
    id: "radiant",
    name: "Radiant",
    eyebrow: "AI agents",
    summary:
      "Agents that create, rewrite, and help you scale a content line personally.",
    includes: [
      "Everything in Platinum",
      "Hooks, captions, scripts, and rewrites",
      "Series angles and publish moves for your account",
      "40 agent turns a day",
    ],
  },
];

/** Creator markets, largest first. Prices are monthly and set for local spending power. */
export const PLAN_COUNTRIES: PlanCountry[] = [
  { code: "US", name: "United States", currency: "USD", locale: "en-US", creators: "16.9M", prices: { silver: 9, platinum: 19, radiant: 39 } },
  { code: "ID", name: "Indonesia", currency: "IDR", locale: "id-ID", creators: "15.3M", prices: { silver: 49000, platinum: 99000, radiant: 199000 } },
  { code: "PK", name: "Pakistan", currency: "PKR", locale: "en-PK", creators: "12.4M", prices: { silver: 750, platinum: 1590, radiant: 3290 } },
  { code: "BR", name: "Brazil", currency: "BRL", locale: "pt-BR", creators: "12.1M", prices: { silver: 29, platinum: 59, radiant: 119 } },
  { code: "BD", name: "Bangladesh", currency: "BDT", locale: "en-BD", creators: "8.45M", prices: { silver: 299, platinum: 649, radiant: 1299 } },
  { code: "IN", name: "India", currency: "INR", locale: "en-IN", creators: "6.62M", prices: { silver: 249, platinum: 499, radiant: 999 } },
  { code: "TH", name: "Thailand", currency: "THB", locale: "th-TH", creators: "6.32M", prices: { silver: 149, platinum: 299, radiant: 599 } },
  { code: "VN", name: "Vietnam", currency: "VND", locale: "vi-VN", creators: "5.96M", prices: { silver: 79000, platinum: 169000, radiant: 349000 } },
  { code: "NG", name: "Nigeria", currency: "NGN", locale: "en-NG", creators: "5.72M", prices: { silver: 3900, platinum: 7900, radiant: 15900 } },
  { code: "PH", name: "Philippines", currency: "PHP", locale: "en-PH", creators: "5.14M", prices: { silver: 199, platinum: 399, radiant: 799 } },
  { code: "NP", name: "Nepal", currency: "NPR", locale: "ne-NP", creators: "4.48M", prices: { silver: 349, platinum: 749, radiant: 1499 } },
  { code: "SA", name: "Saudi Arabia", currency: "SAR", locale: "ar-SA", creators: "4.36M", prices: { silver: 29, platinum: 59, radiant: 119 } },
  { code: "IQ", name: "Iraq", currency: "IQD", locale: "ar-IQ", creators: "4.20M", prices: { silver: 4500, platinum: 9500, radiant: 19500 } },
  { code: "ET", name: "Ethiopia", currency: "ETB", locale: "en-ET", creators: "4.03M", prices: { silver: 299, platinum: 649, radiant: 1299 } },
  { code: "MY", name: "Malaysia", currency: "MYR", locale: "ms-MY", creators: "3.55M", prices: { silver: 19, platinum: 39, radiant: 79 } },
];

export function countryByCode(code: string | undefined): PlanCountry {
  return PLAN_COUNTRIES.find((c) => c.code === code) || PLAN_COUNTRIES[0];
}

export function formatPlanPrice(country: PlanCountry, amount: number): string {
  return new Intl.NumberFormat(country.locale, {
    style: "currency",
    currency: country.currency,
    maximumFractionDigits: 0,
  }).format(amount);
}
