# WFO Attendance Frontend

Standalone static web UI for viewing your WFO/WFH calendar, quarterly percentage metrics, and managing manual day overrides (`Office`, `Office Work / Corrected`, `Leave`, `WFH`).

## Run Locally

Serve this folder with any static file server (separate from the FastAPI backend):

```bash
python3 -m http.server 3000 -d workflows/attendance/frontend
```

Open `http://127.0.0.1:3000` in your browser. By default it connects to `http://127.0.0.1:8000`.

## Deploying Separately

Because `frontend/` has zero build step, you can deploy this folder directly to Vercel, Netlify, Cloudflare Pages, GitHub Pages, or Nginx.

To point the deployed frontend at your backend server:

1. **In-app Settings**: Click **Settings** in the top-right corner and enter your Backend API Base URL (and optional API Key). This saves in `localStorage`.
2. **Static config**: Or inject `window.__MI_CONFIG__ = { apiBaseUrl: "https://your-api.example.com" }` before loading `./app.js`, or edit the fallback URL in `config.js`.

Make sure `CORS_ORIGINS` on your FastAPI backend includes your deployed frontend origin (or `*`).
