const STEPS = [
  {
    number: "01",
    title: "Create",
    body: "Start a draft, cut a reel, or ask AI for a hook, caption, or script.",
  },
  {
    number: "02",
    title: "Update",
    body: "Use the score and AI recommendations to change the post before you publish.",
  },
  {
    number: "03",
    title: "Predict",
    body: "Get an AI score for the hook, audience fit, timing, and trend match.",
  },
  {
    number: "04",
    title: "Scale",
    body: "Check trends, keep what works, and plan the next posts from those notes.",
  },
];

export function HomeHow() {
  return (
    <section
      id="how-it-works"
      className="relative border-t border-atelier bg-canvas px-4 py-20 sm:px-6 lg:px-8"
    >
      <div className="mx-auto max-w-7xl">
        <p className="font-display text-xs tracking-[0.28em] text-champagne uppercase">
          How it works
        </p>
        <h2 className="font-display mt-4 max-w-3xl text-3xl font-semibold tracking-tight text-pearl sm:text-5xl">
          Create, update, predict, and scale in one app.
        </h2>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-muted-atelier sm:text-lg">
          Swappy is an AI app for content creators. You bring the idea. The app
          helps you make it, improve it, score it, and grow it.
        </p>
        <ol className="mt-12 grid gap-5 md:grid-cols-2 xl:grid-cols-4">
          {STEPS.map((step) => (
            <li
              key={step.number}
              className="rounded-2xl border border-atelier bg-surface p-6"
            >
              <p className="font-display text-sm tracking-[0.2em] text-champagne">
                {step.number}
              </p>
              <h3 className="font-display mt-3 text-2xl text-pearl">{step.title}</h3>
              <p className="mt-3 text-sm leading-relaxed text-muted-atelier">
                {step.body}
              </p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
