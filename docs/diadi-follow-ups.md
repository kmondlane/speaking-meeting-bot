# Diadi: cleanups now that the feature PRs are in

PRs #22 to #32 are merged. While they were open, every feature added a line
to `is_diadi_path` in `app/middleware.py`, an `include_router` to
`app/main.py` and its types to the shared `web/src/lib/api/types.ts`; that is
where all of their merge conflicts came from. With nothing else open against
those files, these can be done now:

- Let each Diadi router declare its own paths, and build `is_diadi_path` and
  the `include_router` calls from that list. A path missing from
  `is_diadi_path` is answered as the bot API, asks for an API key, and the
  page shows an error.
- Split `web/src/lib/api/types.ts` by feature, as `lib/api/*.ts` already is.
- Move the remaining `from app.diadi_routes import _me, ...` imports (in
  `analysis_routes.py`, `coach_routes.py`, `diadi_auth.py`,
  `diadi_prep_routes.py`, `goals_routes.py`, `profile_routes.py` and
  `whatsapp_routes.py`) to `app/diadi_access.py` (#33), then drop the
  old-name aliases at the top of `app/diadi_routes.py`.

After each: `ruff check .`, `pytest tests`, and in `web/`
`npm run type-check && npm run lint`; then let CI run e2e.
