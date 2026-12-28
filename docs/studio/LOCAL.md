# Running the Studio locally

## What you need

- The existing API virtualenv and `apps/web`
- FFmpeg and FFprobe on `PATH`
- MongoDB, the same as the rest of the API
- Optional: `GROQ_API_KEY` on the API only, for planning and speech transcripts

Paid keys are not required. Without them, generation stays off unless `STUDIO_SIMULATED_GENERATION=true`.

## Start

From the repo root, with the API environment loaded:

```powershell
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
cd apps\web
npm run dev
```

Open `http://localhost:3000/studio` and sign in. On localhost the page calls `http://127.0.0.1:8000`.

Development stores Studio files under `local_uploads/studio` and the render cache in the temp folder. Both stay out of git.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Studio tests use a real FFmpeg, an in-memory database and the simulated provider. They do not call paid APIs.

## Cloud

Do not turn the Studio on in production until S3 works for the API and you have approved the cost of CPU rendering. `STUDIO_WORKER` is off outside development. Leave paid generation off until the keys and caps are set. Merging this branch to `main` deploys the website. Keep Studio work on `feature/ai-creative-studio` until you decide to merge.
