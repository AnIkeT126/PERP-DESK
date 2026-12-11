# Operator dashboard

This Next.js app is the browser UI for the local paper-mode API. See the [project README](../README.md) for setup, API configuration, the safety model, and the full project layout.

Run it from this directory after starting the API:

```bash
npm ci
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev
```

The operator token is entered in the dashboard and sent only as a bearer header to the configured API. Production builds can set `NEXT_PUBLIC_API_URL` at build time.
