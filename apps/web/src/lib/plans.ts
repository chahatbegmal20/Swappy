export type PlanId = "silver" | "platinum" | "radiant" | "studio" | "house";
export type PlanAudience = "individual" | "business";

export interface PlanCountry {
  code: string;
  name: string;
  currency: string;
  locale: string;
  creators: string;
  /** Weekly price in major units, rounded for that market. */
  prices: Record<PlanId, number>;
}

export const PLANS: {
  id: PlanId;
  audience: PlanAudience;
  name: string;
  eyebrow: string;
  summary: string;
  includes: string[];
}[] = [
  {
    id: "silver",
    audience: "individual",
    name: "Silver",
    eyebrow: "In-house model",
    summary:
      "2 free prompts at signup, refreshed every 28 days, then Swappy’s in-house model scores trends and the rest of the draft.",
    includes: [
      "2 free prompts, refreshed every 28 days",
      "In-house scores for trends, audience, timing, and the full draft",
      "Download the original upload after the score",
    ],
  },
  {
    id: "platinum",
    audience: "individual",
    name: "Platinum",
    eyebrow: "AI recommendations",
    summary:
      "Qwen scores trends and every other part of the project you choose, then writes the next edit.",
    includes: [
      "Qwen scores trends, audience, timing, and the full draft",
      "A personalised recommendation and a ready next move",
      "One-button download of the edit and the original file",
      "20 AI recommendations a day",
    ],
  },
  {
    id: "radiant",
    audience: "individual",
    name: "Radiant",
    eyebrow: "AI help",
    summary:
      "AI that recommends, edits, and helps you grow a content line in your voice.",
    includes: [
      "Qwen scores trends and the rest of the draft",
      "Hooks, captions, scripts, and edits you can download",
      "Series ideas and publish moves for your account",
      "40 AI turns a day",
    ],
  },
  {
    id: "studio",
    audience: "business",
    name: "Business",
    eyebrow: "Weekly studio",
    summary:
      "A shared studio for a brand. Weekly AI recommendations and edits for the whole account.",
    includes: [
      "Qwen scores trends and the rest of the brand’s drafts",
      "Team-ready recommendations and edits you can download",
      "Trends inside the signed-in app",
      "40 AI turns a day",
    ],
  },
  {
    id: "house",
    audience: "business",
    name: "Business Plus",
    eyebrow: "Full week",
    summary:
      "The fuller house plan. AI recommends, edits, and helps scale the content line with you.",
    includes: [
      "Qwen scores trends and the rest of the content line",
      "Higher weekly pace for creation and edits",
      "Download each edit and the original upload",
      "80 AI turns a day",
    ],
  },
];

/** Creator markets, largest first. Prices are weekly. */
export const PLAN_COUNTRIES: PlanCountry[] = [
  { code: "US", name: "United States", currency: "USD", locale: "en-US", creators: "16.9M", prices: { silver: 9, platinum: 19, radiant: 39, studio: 79, house: 159 } },
  { code: "ID", name: "Indonesia", currency: "IDR", locale: "id-ID", creators: "15.3M", prices: { silver: 49000, platinum: 99000, radiant: 199000, studio: 429000, house: 869000 } },
  { code: "PK", name: "Pakistan", currency: "PKR", locale: "en-PK", creators: "12.4M", prices: { silver: 750, platinum: 1590, radiant: 3290, studio: 6590, house: 13250 } },
  { code: "BR", name: "Brazil", currency: "BRL", locale: "pt-BR", creators: "12.1M", prices: { silver: 29, platinum: 59, radiant: 119, studio: 255, house: 512 } },
  { code: "BD", name: "Bangladesh", currency: "BDT", locale: "en-BD", creators: "8.45M", prices: { silver: 299, platinum: 649, radiant: 1299, studio: 2590, house: 5290 } },
  { code: "IN", name: "India", currency: "INR", locale: "en-IN", creators: "6.62M", prices: { silver: 249, platinum: 499, radiant: 999, studio: 2190, house: 4390 } },
  { code: "TH", name: "Thailand", currency: "THB", locale: "th-TH", creators: "6.32M", prices: { silver: 149, platinum: 299, radiant: 599, studio: 1290, house: 2590 } },
  { code: "VN", name: "Vietnam", currency: "VND", locale: "vi-VN", creators: "5.96M", prices: { silver: 79000, platinum: 169000, radiant: 349000, studio: 690000, house: 1390000 } },
  { code: "NG", name: "Nigeria", currency: "NGN", locale: "en-NG", creators: "5.72M", prices: { silver: 3900, platinum: 7900, radiant: 15900, studio: 34200, house: 68900 } },
  { code: "PH", name: "Philippines", currency: "PHP", locale: "en-PH", creators: "5.14M", prices: { silver: 199, platinum: 399, radiant: 799, studio: 1750, house: 3490 } },
  { code: "NP", name: "Nepal", currency: "NPR", locale: "ne-NP", creators: "4.48M", prices: { silver: 349, platinum: 749, radiant: 1499, studio: 3090, house: 6190 } },
  { code: "SA", name: "Saudi Arabia", currency: "SAR", locale: "ar-SA", creators: "4.36M", prices: { silver: 29, platinum: 59, radiant: 119, studio: 255, house: 512 } },
  { code: "IQ", name: "Iraq", currency: "IQD", locale: "ar-IQ", creators: "4.20M", prices: { silver: 4500, platinum: 9500, radiant: 19500, studio: 39500, house: 79500 } },
  { code: "ET", name: "Ethiopia", currency: "ETB", locale: "en-ET", creators: "4.03M", prices: { silver: 299, platinum: 649, radiant: 1299, studio: 2590, house: 5290 } },
  { code: "MY", name: "Malaysia", currency: "MYR", locale: "ms-MY", creators: "3.55M", prices: { silver: 19, platinum: 39, radiant: 79, studio: 169, house: 339 } },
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
