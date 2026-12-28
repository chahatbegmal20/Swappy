# Studio architecture

The Studio turns a prompt and the user's own files into a photo or a video, then changes that piece from plain-language requests. It lives on the existing FastAPI app and Next.js site. There is no new queue service and no always-on GPU.

## Flow

1. The signed-in creator opens `/studio` and describes the piece, or starts from their own files.
2. `projects.converse` plans a timeline, or turns a later message into structured edit operations.
3. Each change is stored as an immutable version. Undo, redo and restore move the current version.
4. If shots still need pictures, the page shows a quote. Generation starts only after the owner approves that total.
5. When every scene has a picture, a worker renders a preview. Export renders the same timeline at full size.
6. The quality report measures the file. A check may offer one structured fix.

A crop, grade, caption or music change does not call a generative model.

## Where the code is

| Area | Module |
| --- | --- |
| Schemas and edit operations | `apps/api/studio/schemas.py` |
| Projects, versions, conversation | `apps/api/studio/projects.py` |
| Planning and plain-language edits | `planner.py`, `edits.py`, `patches.py` |
| Looks, captions, sound, render | `looks.py`, `text.py`, `sound.py`, `render.py` |
| Jobs, budget, policy, storage | `jobs.py`, `budget.py`, `policy.py`, `store.py` |
| Providers | `providers/registry.json`, `router.py`, `fal.py`, `gemini.py`, `simulated.py` |
| HTTP | `apps/api/routers/studio.py` |
| Page | `apps/web/src/app/studio`, `apps/web/src/features/studio` |

## Safety

- Every project route checks that the caller owns the project. A missing project and someone else's project both return 404.
- Uploads are checked by file signature, size and duration. Filenames are not used as storage keys.
- Media links are signed and expire. The browser never receives a provider key.
- FFmpeg is started only from `ffmpeg.py`, with an argument list. There is no shell.
- User text is passed to the language model as data. A reply can only choose operations the schema allows.
- Paid generation needs a key, `STUDIO_PAID_GENERATION`, a monthly cap, a daily cap, and approval of the quote.

## Jobs

Jobs are documents in MongoDB. A worker holds a lease and renews it. If the worker dies, the lease expires and the job can be claimed again. Finished scene renders are reused from the cache, so a retry does not redo finished work. Cancelling a queued job stops it immediately. A running job is asked to stop.

The worker is on in development and off in the cloud unless `STUDIO_WORKER` is set. Cloud storage for the Studio is S3. GridFS is not used for Studio video.

## Honesty

Quality checks are labelled measured, guideline or model opinion. The Studio does not show a virality score. See [LIMITATIONS.md](LIMITATIONS.md).
