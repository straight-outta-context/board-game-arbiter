# Board Game Arbiter frontend

A small React/Vite client for the API Gateway routes:

- `GET /v1/games`
- `POST /v1/chat`
- `POST /v1/documents`
- `GET /v1/documents/{document_id}`

After an upload is accepted, the client polls the document status route every two seconds until processing succeeds or fails.

## Run locally

In bash:

```bash
cd frontend
npm install
cp .env.example .env.local
# Edit .env.local with the API Gateway output URL, or enter it in the page.
npm run dev
```

In PowerShell:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
# Edit .env.local with the API Gateway output URL, or enter it in the page.
npm run dev
```

Open `http://localhost:5173`. The API URL entered on the page is saved in local storage.

The deploy workflow builds the site with `npm run build` and uploads it to AWS Amplify, as Decision 24 in `infra/README.md` describes.
