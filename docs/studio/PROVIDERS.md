# Studio providers

Prices below are the list prices recorded in `apps/api/studio/providers/registry.json` on 28 December 2026. Check the provider page before relying on them. The quote shown in the Studio is the most a generation may cost, and the owner must approve it.

## Switches

Nothing is charged unless all of these are true:

- `FAL_KEY` or `GEMINI_API_KEY` is set on the API host
- `STUDIO_PAID_GENERATION=true`
- `STUDIO_MONTHLY_CAP_USD` and `STUDIO_USER_DAILY_CAP_USD` are above zero
- the project owner approves the current quote

`STUDIO_SIMULATED_GENERATION=true` makes labelled test patterns. Use it for development. Do not turn it on in production.

Keys are read only by the API. They are never sent to the browser.

## Connected adapters

| Model | Provider | Used for |
| --- | --- | --- |
| FLUX.2 turbo, FLUX.2, FLUX.2 pro | fal | Text to image |
| FLUX.2 edit | fal | Image edit, up to 4 references |
| Wan 2.7 | fal | Text to video and image to video |
| Kling 4 | fal | Text to video and image to video |
| Gemini Omni 1.2 Flash | Gemini | Text to video, image to video, video edit |
| Simulated | local | Labelled test pattern |

Modes prefer cheaper models in Economy and stronger ones in Professional and Cinematic. A fallback stays within the quoted models. The router does not silently move to a much more expensive provider.

fal results are requested as data where the API allows it, so the user's file is not left on a public CDN. Downloads are limited to the provider's own hosts.

## Not connected

- OpenAI images: the public docs did not give a per-image cost that can be bounded before the call.
- Gemini image models: the request format was not confirmed.
- Runway and Luma: not researched yet.
- Veo 3.1 in the Gemini API: shut down on 22 October 2026.
- ComfyUI, ControlNet, SAM 2, rembg: not installed. They would need a GPU or extra services.

Real provider output has not been tested. No paid generation was run.
