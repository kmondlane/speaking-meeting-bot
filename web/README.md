# Diadi web app

The Next.js frontend for Diadi. See [`docs/diadi-setup.md`](../docs/diadi-setup.md)
for running it with the backend.

```
npm ci
npm run dev        # http://localhost:3000
npm run build      # production build (also type-checks)
npm run lint       # ESLint; the build no longer runs it
npm run type-check
```

Settings (in `web/.env.local`, or as build arguments in production):

- `NEXT_PUBLIC_API_URL`: the backend's URL, for example `http://localhost:7014`.
- `NEXT_PUBLIC_WS_URL`: the backend's WebSocket URL, for example `ws://localhost:7014`.
  Defaults to the API URL with `http` swapped for `ws`.

The API client is in `src/lib/api`. It sends the session cookie with every
request and never sends a MeetingBaas key; the server uses its own.
