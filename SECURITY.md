# Security policy

## How keys are handled

- Real API keys live only in a local `.env` file, which git ignores. `.env.example` lists names only, with placeholders.
- Code reads keys only from environment variables (loaded from `.env` by one config module). Keys are never taken from command-line arguments and never printed; any log or error shows at most the last 4 characters.
- A pre-commit hook (gitleaks) blocks commits that contain secrets. We never skip it.
- Before the repo goes public, `scripts/security_check.sh` scans the whole history for secrets and for the exact values in `.env`; the steps are in `scripts/pre_public_checklist.md`.
- If a key is ever exposed, we rotate it first, then clean up. Deleting a commit is not enough.

## What replay mode guarantees

Replay is the default. It re-scores model answers saved in the committed cache.

- It makes no network calls and needs no API key, so a judge can run everything with no credentials.
- A request missing from the cache fails with a clear message. It never silently calls a live model.
- Live mode must be switched on explicitly and prints the planned number of calls first.
- Each run writes a `manifest.json` of file hashes. `python -m factory.provenance verify --run-dir <run>` (soon `prf verify`) reports any file that has changed.

## Licensed material

We do not include the NBC 2016 PDF or text from it, CubiCasa5K, or system fonts. See `THIRD_PARTY.md`.

## Reporting a problem

Please do not open a public issue for a security problem. Use GitHub's private "Report a vulnerability" option on this repository (Security tab), or contact the team through the Innodata AI Hackathon submission channel. We aim to reply within 3 days. This is a hackathon project with no real user data.
