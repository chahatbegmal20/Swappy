# Studio Agents (shared free Groq)

Swappy’s Agents lane calls **Groq’s free chat API**. End users do **not** paste keys. Gemini is not used.

## Operator setup

1. Create a free key at [Groq console keys](https://console.groq.com/keys).
2. Put the long secret in the API `.env` (or the API host env). Do not put it in the website or in git.

```bash
GROQ_API_KEY=your_groq_secret
AGENT_DAILY_CHAT_LIMIT=40
AGENT_DEFAULT_MODEL=openai/gpt-oss-20b
# AGENT_FREE_MODELS=openai/gpt-oss-20b,openai/gpt-oss-120b,qwen/qwen3.8-27b
```

3. Restart the API. Sign in, open Agents, and send one message.

## What users see

- Model picker: GPT-OSS 20B (default), GPT-OSS 120B, Qwen 3.8 27B
- Optional project context + trend radar
- Daily remaining chat count
- 503 if `GROQ_API_KEY` is missing or rejected
- 429 if Groq’s free limit is hit

## Limits

- Free quota is on **your** Groq account, shared by every Swappy user.
- `AGENT_DAILY_CHAT_LIMIT` is a per-user cap. It does not raise Groq’s quota.
- Prefer GPT-OSS 20B when traffic is high. Use 120B when you want a stronger draft.
