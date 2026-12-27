# NadirCare web client

Single-page client for the existing FastAPI backend. Upload a JPG, PNG, or PDF blood count report and show the recommendation from `POST /upload`.

## Run locally

Start the API from the repository root:

```bash
./start_backend.sh
```

Then, in this directory:

```bash
npm install
npm run dev
```

The dev server proxies `/api/*` to `http://127.0.0.1:8000`.

## Production API

Set `VITE_API_BASE` to the deployed API origin before building, for example `https://nadircare-backend.onrender.com`. The client calls `${VITE_API_BASE}/upload`. When the variable is unset, requests go to `/api/upload`.

Uploads are limited to 10 MB. The backend checks whether the document appears to be a CBC report and requires a readable absolute neutrophil count with units before returning a recommendation. Analysis uses the configured OpenRouter API key.
