const STEPS = [
  {
    number: "01",
    title: "Upload a draft",
    body: "Add a video, image, audio clip, or script you are about to post.",
  },
  {
    number: "02",
    title: "Get an AI score",
    body: "Swappy checks the hook, audience fit, timing, and trend match, then tells you what to change.",
  },
  {
    number: "03",
    title: "Edit and post",
    body: "Cut the reel, add a song, and use the AI notes before you publish.",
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
        <h2 className="font-display mt-4 max-w-2xl text-3xl font-semibold tracking-tight text-pearl sm:text-5xl">
          Three steps from draft to a clearer post.
        </h2>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-muted-atelier sm:text-lg">
          Swappy is an AI app for content creators. You bring the draft. The app
          scores it, suggests the next edit, and helps you finish the reel.
        </p>
        <ol className="mt-12 grid gap-5 md:grid-cols-3">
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
