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
