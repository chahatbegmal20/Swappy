# Studio Agents (shared free Gemini)

Swappy’s Agents lane uses **Google ADK + Gemini Developer API** on a **single free AI Studio key** owned by the platform. End users do **not** paste keys.

## Operator setup

1. Create a free key at [Google AI Studio](https://aistudio.google.com/apikey).
2. Set on the API host (local `.env` or ECS task env):

```bash
GOOGLE_API_KEY=your_ai_studio_key
# optional alias:
# GEMINI_API_KEY=...

# Soft per-user daily chat cap (protects shared free quota)
AGENT_DAILY_CHAT_LIMIT=40

# Optional: comma-separated free Flash/Lite models
AGENT_FREE_MODELS=gemini-flash-lite-latest,gemini-flash-latest,gemini-3.5-flash-lite,gemini-3.5-flash
AGENT_DEFAULT_MODEL=gemini-flash-lite-latest
```

3. Install API deps (`google-adk`, `google-genai`) from `requirements-api.txt` and redeploy the API image.
4. Open Studio → **Agents** and send a message while signed in.

## What users see

- Model picker (Flash / Flash Lite only)
- Optional project context + trend radar
- Daily remaining chat count
- Friendly errors when Google returns **429** (free-tier rate limit) or when the platform key is missing (**503**)

## Limits to expect

- Free-tier RPM/TPM/RPD are per **Google project**, shared by all Swappy users.
- `AGENT_DAILY_CHAT_LIMIT` is a soft per-Swappy-user cap; it does not raise Google’s quotas.
- Free-tier prompts may be used by Google to improve products (AI Studio free tier policy).
- Prefer **Flash Lite** when traffic is high.

## API surface

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/v1/agents/models` | Allowlisted free models |
| GET | `/api/v1/agents/status` | Configured? remaining chats |
| PUT | `/api/v1/agents/settings` | Preferred model |
| POST | `/api/v1/agents/chat` | Run the creator coach agent |

Auth: same JWT `Bearer` token as the rest of the Studio API.
