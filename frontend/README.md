# Board Game Arbiter frontend

A small React/Vite client for the API Gateway routes:

- `GET /v1/games`
- `POST /v1/chat`
- `POST /v1/documents`
- `POST /v1/documents/{document_id}/ingestion`
- `GET /v1/documents/{document_id}`

The client asks the API for a five-minute presigned URL, uploads the file directly to the existing data bucket's `raw/` prefix, and then calls the ingestion route. This keeps the file out of the API Gateway and Lambda request payload. After ingestion is accepted, the client polls the document status route every two seconds until processing succeeds or fails.

## Run locally

In bash:

```bash
cd frontend
npm install
cp .env.example .env.local
# Edit .env.local with the API Gateway output URL.
npm run dev
```

In PowerShell:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
# Edit .env.local with the API Gateway output URL.
npm run dev
```

Open `http://localhost:5173`. The API URL is supplied at build time through `VITE_API_BASE_URL`; it cannot be changed from the page.

The deploy workflow builds the site with `npm run build` and uploads it to AWS Amplify, as Decision 24 in `infra/README.md` describes.

## Run the offline demo

The demo starts the real frontend, opens it in a visible browser, and types a Catan rules question. After showing a dummy ruling with a rulebook citation, it fills out the rulebook form, uploads an in-memory placeholder, simulates processing, and asks a second question in the same conversation. It intercepts the frontend's API requests inside the demo browser, so it does not need a real PDF, AWS resources, AWS credentials, or an `.env.local` file. Close the browser window to stop the demo.

From the repository root:

```
cd frontend
npm install
npm run demo
```

The script first tries Playwright's Chromium browser and then locally installed Google Chrome or Microsoft Edge. If none is available, install Chromium once with `npx playwright install chromium` and run the demo again. `npm run demo:headless` runs the same flow without a visible browser for automated verification.
