# Unified Studio

## AI routing

`apps/api/ai` holds the model registry, plan entitlements, capability router, Google AI provider and usage records.

- Video generation and editing: `gemini-omni-1.2-flash`.
- Image generation and editing: `gemini-nano-banana-3`.
- Premium analysis and planning: `gemini-3.8-flash`. Omni is a video generator, so understanding uses this model and the app says so.
- Voiceover: `gemini-3.8-flash-tts`, Platinum and above.
- Conversation: `openai/gpt-oss-20b` on Free and Silver. Platinum and above can choose `openai/gpt-oss-20b`, `openai/gpt-oss-120b` or `qwen/qwen3.8-27b`.

Every AI call is stored in `StudioAIOperation` with the requested, resolved and actual model, provider, duration, tokens, cost, status and any fallback reason.

## Analysis by plan

- Free: measured checks, three suggestions, 3 a day.
- Silver: measured checks and short AI suggestions that can be applied, 8 a day.
- Platinum: Gemini watches up to 45 s in full, or 8 sampled frames beyond that, 6 a day.
- Radiant: 60 s in full or 12 frames, 10 a day.
- Business: Radiant's depth plus business review. Business Plus: 75 s or 14 frames, 16 a day.

Results are cached by media, edit, metadata, model and depth. Readiness is an assessment of the content. It does not predict views.

## New API routes

Under `/api/v1/studio`:

- `PUT /ai/model`, `GET /music`
- `POST /projects/{id}/place`, `/create`, `/voiceover`, `/music`, `/confirm`
- `GET /projects/{id}/assets/{asset_id}/clips`
- `POST /projects/{id}/analyses`, `/analyses/{analysis_id}/apply`
- `PATCH /projects/{id}` accepts `metadata`; `POST /projects/{id}/messages` accepts `model`.

New collections: `studio_ai_operations`, `studio_analyses`, `studio_media_features`. Changes are additive.

## Workspace

`apps/web/src/features/studio` contains the home screen, tool rail, live canvas, timeline, AI Help, insights and export. The Edit view plays source media directly, so volume changes are heard at once. The Rendered view shows transitions, looks and built-in sounds.

The former Score, Editor and AI help pages now redirect into Studio: `/upload` to `?start=analyse`, `/editor` to `?start=upload` and `/agents` to `?start=help`. Earlier scored drafts stay available from Home at `/project/{id}`, and an earlier AI help conversation can be read from the AI Help picker.

## Deployment

Deploy the API before the website. The older API cannot read timelines that use the new fields. Add `GEMINI_API_KEY` to the live API task before expecting Gemini there.
