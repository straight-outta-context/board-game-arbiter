import { useEffect, useState } from "react";

const DEFAULT_URL = import.meta.env.VITE_API_BASE_URL || "";

class EndpointError extends Error {
  constructor(status, payload, rawBody) {
    const message = payload?.error?.message || rawBody || `Request failed (${status})`;
    super(message);
    this.name = "EndpointError";
    this.status = status;
    this.payload = payload;
    this.rawBody = rawBody;
  }
}

async function apiRequest(baseUrl, path, options = {}) {
  if (!baseUrl.trim()) throw new Error("Enter your API Gateway URL first.");
  const response = await fetch(`${baseUrl.replace(/\/$/, "")}${path}`, options);
  const rawBody = await response.text();
  let data = {};
  try {
    data = rawBody ? JSON.parse(rawBody) : {};
  } catch {
    // Preserve non-JSON error bodies for display below.
  }
  if (!response.ok) {
    const error = new Error(data?.error?.message || rawBody || `Request failed (${response.status})`);
    error.status = response.status;
    error.payload = data;
    error.rawBody = rawBody;
    throw error;
  }
  return data;
}

const DOCUMENT_STATUS_POLL_INTERVAL_MS = 2000;

function wait(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

async function waitForDocumentProcessing(baseUrl, documentId, onStatus) {
  while (true) {
    const data = await apiRequest(
      baseUrl,
      `/v1/documents/${encodeURIComponent(documentId)}`,
    );
    onStatus(data);
    if (data.finished) return data;
    await wait(DOCUMENT_STATUS_POLL_INTERVAL_MS);
  }
}

function errorStatus(error) {
  return {
    type: "error",
    message: error.message,
    httpStatus: error.status,
    payload: error.payload,
    rawBody: error.rawBody,
  };
}

function Status({ value }) {
  if (!value.message) return null;
  const responseBody = value.payload && Object.keys(value.payload).length
    ? JSON.stringify(value.payload, null, 2)
    : value.rawBody;
  return (
    <div className={`status ${value.type}`} role="status">
      <p>{value.httpStatus ? `HTTP ${value.httpStatus}: ` : ""}{value.message}</p>
      {responseBody && (
        <details>
          <summary>Endpoint response</summary>
          <pre>{responseBody}</pre>
        </details>
      )}
    </div>
  );
}

export default function App() {
  const [apiUrl, setApiUrl] = useState(() => localStorage.getItem("bga-api-url") || DEFAULT_URL);
  const [games, setGames] = useState([]);
  const [gamesStatus, setGamesStatus] = useState({});
  const [gameName, setGameName] = useState("");
  const [query, setQuery] = useState("");
  const [useRetrieval, setUseRetrieval] = useState(true);
  const [conversationId, setConversationId] = useState("");
  const [answer, setAnswer] = useState(null);
  const [chatStatus, setChatStatus] = useState({});
  const [uploadStatus, setUploadStatus] = useState({});
  const [uploading, setUploading] = useState(false);

  const loadGames = async () => {
    setGamesStatus({ type: "loading", message: "Loading games…" });
    try {
      const data = await apiRequest(apiUrl, "/v1/games");
      setGames(data.games || []);
      if (!gameName && data.games?.length) setGameName(data.games[0]);
      setGamesStatus({ type: "success", message: `${data.games?.length || 0} games available` });
    } catch (error) {
      setGamesStatus(errorStatus(error));
    }
  };

  useEffect(() => {
    if (apiUrl) loadGames();
    // Load once on startup; the Connect button handles later URL changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const connect = (event) => {
    event.preventDefault();
    localStorage.setItem("bga-api-url", apiUrl.trim().replace(/\/$/, ""));
    loadGames();
  };

  const askQuestion = async (event) => {
    event.preventDefault();
    setChatStatus({ type: "loading", message: "Consulting the rulebook…" });
    setAnswer(null);
    try {
      const body = { game_name: gameName, query, use_retrieval: useRetrieval };
      if (conversationId) body.conversation_id = conversationId;
      const data = await apiRequest(apiUrl, "/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      setConversationId(data.conversation_id);
      setAnswer(data);
      setChatStatus({ type: "success", message: "Ruling ready" });
    } catch (error) {
      setChatStatus(errorStatus(error));
    }
  };

  const uploadDocument = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    setUploading(true);
    setUploadStatus({ type: "loading", message: "Uploading document…" });
    const fields = new FormData(form);
    const metadata = {
      game_name: fields.get("game_name"),
      authority: fields.get("authority"),
      source_title: fields.get("source_title"),
    };
    const optional = ["edition_id", "source_type", "source_url", "source_version", "language"];
    optional.forEach((key) => {
      const value = fields.get(key)?.trim();
      if (value) metadata[key] = value;
    });
    const body = new FormData();
    body.append("metadata", new Blob([JSON.stringify(metadata)], { type: "application/json" }));
    body.append("file", fields.get("file"));
    try {
      const data = await apiRequest(apiUrl, "/v1/documents", { method: "POST", body });
      form.reset();
      setUploadStatus({
        type: "loading",
        message: `Processing ${data.document_id}…`,
      });
      const result = await waitForDocumentProcessing(
        apiUrl,
        data.document_id,
        (status) => setUploadStatus({
          type: "loading",
          message: `Processing ${status.document_id} (${status.status})…`,
        }),
      );
      if (result.status === "succeeded") {
        setUploadStatus({
          type: "success",
          message: `Ready: ${result.document_id}`,
        });
      } else {
        setUploadStatus({
          type: "error",
          message: `Processing ${result.status}: ${result.document_id}`,
          payload: result,
        });
      }
    } catch (error) {
      setUploadStatus(errorStatus(error));
    } finally {
      setUploading(false);
    }
  };

  return (
    <main>
      <header className="hero">
        <div className="eyebrow">RULES DESK · OPEN</div>
        <h1>Board Game <em>Arbiter</em></h1>
        <p>Settle the table. Cite the rules. Keep the game moving.</p>
      </header>

      <form className="connection" onSubmit={connect}>
        <label htmlFor="apiUrl">API Gateway URL</label>
        <div className="inline">
          <input id="apiUrl" type="url" placeholder="https://abc123.execute-api.us-east-1.amazonaws.com" value={apiUrl} onChange={(e) => setApiUrl(e.target.value)} required />
          <button type="submit" className="secondary">Connect</button>
        </div>
        <Status value={gamesStatus} />
      </form>

      <section className="grid">
        <article className="card ruling-card">
          <span className="card-number">01</span>
          <h2>Ask for a ruling</h2>
          <p className="muted">Choose a game and describe the disagreement.</p>
          <form onSubmit={askQuestion}>
            <label htmlFor="gameName">Game</label>
            {games.length ? (
              <select id="gameName" value={gameName} onChange={(e) => setGameName(e.target.value)} required>
                {games.map((game) => <option key={game}>{game}</option>)}
              </select>
            ) : (
              <input id="gameName" value={gameName} onChange={(e) => setGameName(e.target.value)} placeholder="Catan" required />
            )}
            <label htmlFor="query">Question</label>
            <textarea id="query" rows="5" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Can I build a road through another player's settlement?" required />
            <label className="retrieval-option" htmlFor="useRetrieval">
              <input
                id="useRetrieval"
                type="checkbox"
                checked={useRetrieval}
                onChange={(e) => setUseRetrieval(e.target.checked)}
              />
              <span>
                Search rulebooks
                <small>Use retrieved passages and return source citations.</small>
              </span>
            </label>
            <button type="submit" disabled={chatStatus.type === "loading"}>Ask the arbiter</button>
            <Status value={chatStatus} />
          </form>

          {answer && (
            <div className="answer">
              <span className="stamp">RULING</span>
              <p>{answer.answer}</p>
              {answer.sources?.length > 0 && <div className="sources">
                <h3>Sources</h3>
                {answer.sources.map((source, index) => (
                  <blockquote key={`${source.source_title}-${index}`}>
                    <strong>{source.source_title}</strong>{source.page && ` · p. ${source.page}`}
                    {source.excerpt && <p>{source.excerpt}</p>}
                  </blockquote>
                ))}
              </div>}
            </div>
          )}
        </article>

        <article className="card upload-card">
          <span className="card-number">02</span>
          <h2>Add a rulebook</h2>
          <p className="muted">Upload a PDF and its source details. This page will wait until processing finishes.</p>
          <form onSubmit={uploadDocument}>
            <label htmlFor="uploadGame">Game name</label>
            <input id="uploadGame" name="game_name" list="game-options" placeholder="Game title" required />
            <datalist id="game-options">{games.map((game) => <option key={game} value={game} />)}</datalist>
            <label htmlFor="sourceTitle">Source title</label>
            <input id="sourceTitle" name="source_title" placeholder="Official Rulebook" required />
            <div className="two-col">
              <div><label htmlFor="authority">Authority</label><select id="authority" name="authority"><option value="official">Official</option><option value="unofficial">Unofficial</option></select></div>
              <div><label htmlFor="language">Language</label><input id="language" name="language" defaultValue="en" /></div>
            </div>
            <div className="two-col">
              <div><label htmlFor="edition">Edition</label><input id="edition" name="edition_id" placeholder="Optional" /></div>
              <div><label htmlFor="version">Version</label><input id="version" name="source_version" placeholder="Optional" /></div>
            </div>
            <label htmlFor="sourceType">Source type</label>
            <input id="sourceType" name="source_type" placeholder="official_rulebook" />
            <label htmlFor="sourceUrl">Source URL</label>
            <input id="sourceUrl" name="source_url" type="url" placeholder="https://… (optional)" />
            <label className="file-picker" htmlFor="file"><span>Choose PDF</span><input id="file" name="file" type="file" accept="application/pdf,.pdf" required /></label>
            <button type="submit" disabled={uploading}>{uploading ? "Processing…" : "Upload rulebook"}</button>
            <Status value={uploadStatus} />
          </form>
        </article>
      </section>
      <footer>Board Game Arbiter · Four endpoints, one rules desk</footer>
    </main>
  );
}
