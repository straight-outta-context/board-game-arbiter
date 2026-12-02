# Board Game Arbiter frontend

A small React/Vite client for all three API Gateway routes:

- `GET /v1/games`
- `POST /v1/chat`
- `POST /v1/documents`

## Run locally

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
# Edit .env.local with the API Gateway output URL, or enter it in the page.
npm run dev
```

Open `http://localhost:5173`. The API URL entered on the page is saved in local storage.

For a production bundle, run `npm run build`, then host the generated `dist` directory with any static file server.
