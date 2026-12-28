# Studio implementation state

Branch: `feature/ai-creative-studio`. Not merged to `main`. Merging would deploy the website.

## Unified Studio

See `UNIFIED_STUDIO.md`. On 28 December 2026, `pytest tests` passed 124 tests, and the web typecheck, lint and production build passed. A local 3-second 360p clip was generated with `gemini-omni-1.2-flash` (US$0.08), and a premium analysis ran on `gemini-3.8-flash` (US$0.017).

## Done

- Timeline, versions, uploads, jobs, budget holds and provider routing
- FFmpeg renderer with cached scene renders, captions, looks and a measured quality report
- Planner, plain-language edits, and the `/studio` page
- Automated tests with real FFmpeg and simulated generation
- Local browser check: a talking clip was cut, captioned, previewed and exported; a photo took a Canon 350D inspired look; a from-scratch request produced labelled simulated shots
- Five Studio skills in `.claude/skills`

## Test results

- `pytest tests`: 100 passed on 28 December 2026, after the reply and schema-retry fixes.
- Web typecheck, lint and production build were run on the same branch.
- Local talking export: 1080 x 1920, 11.23 s, loudness -14.1 LUFS, all checks passed. The page showed the checks, captions download, undo, redo and cancel.
- Local photo: preview 1440 x 960, full export 2400 x 1600, Canon 350D inspired look applied. Compare showed the original beside the graded photo.
- Simulated city preview: 960 x 540, 8.00 s, marked as a test pattern. The quality report failed the simulated-shots check, which is the intended warning.
- A file dropped on the Files panel was stored and shown in the project.

## Decisions

- FFmpeg renders the timeline. Remotion is not used.
- Paid generation stays off until keys, caps and approval are set.
- Cloud rendering stays off by default.
- The Studio shows checks, not a virality score. The existing classifier scored at chance on its own dataset.
- No new cloud resources were created.

## Blocked on you

- `FAL_KEY` and `GEMINI_API_KEY`, plus approval to spend, before any real generation
- Working S3 on the live API, and approval before cloud rendering is switched on
- Approval before this branch is merged or deployed

## Next

Keep the branch unmerged. After you approve, connect one provider in a non-production environment and test one short paid shot.
