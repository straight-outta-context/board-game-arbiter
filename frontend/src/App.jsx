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
  if (!baseUrl.trim()) throw new Error("The API endpoint is not configured.");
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
const DOCUMENT_ID_PATTERN = /\bdoc_[a-z0-9_-]+\b/gi;

function userText(value) {
  return String(value ?? "")
    .replace(/processing failed:\s*(?:doc_[a-z0-9_-]+|the document)/gi, "Processing failed")
    .replace(DOCUMENT_ID_PATTERN, "the document");
}

function sourceUrl(value) {
  try {
    const url = new URL(String(value ?? ""));
    return ["http:", "https:"].includes(url.protocol) ? url.href : "";
  } catch {
    return "";
  }
}

function bodyText(value) {
  return userText(value).replace(
    /(\p{L})[\s\p{Cf}]+\p{Lu}[\s\p{Cf}]+(?=\p{L})/gu,
    "$1 ",
  );
}

function sectionText(value) {
  const text = userText(value).trim();
  return text.replace(
    /(\p{Ll})[\p{Cf}\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]*\p{Lu}$/u,
    "$1",
  );
}

function excerptText(excerpt, section) {
  const text = bodyText(excerpt).trim();
  const heading = userText(section).trim();
  if (!heading) return text;

  let textIndex = 0;
  let headingIndex = 0;
  const isInvisible = (character) => /\p{Cf}/u.test(character || "");

  while (headingIndex < heading.length) {
    while (isInvisible(heading[headingIndex])) headingIndex += 1;
    while (isInvisible(text[textIndex])) textIndex += 1;
    if (text[textIndex] === "\\") textIndex += 1;

    if (/\s/u.test(heading[headingIndex] || "")) {
      if (!/\s/u.test(text[textIndex] || "")) return text;
      while (/\s/u.test(heading[headingIndex] || "") || isInvisible(heading[headingIndex])) headingIndex += 1;
      while (/\s/u.test(text[textIndex] || "") || isInvisible(text[textIndex])) textIndex += 1;
      continue;
    }

    if ((heading[headingIndex] || "").toLocaleLowerCase() !== (text[textIndex] || "").toLocaleLowerCase()) {
      return text;
    }
    headingIndex += 1;
    textIndex += 1;
  }

  return text.slice(textIndex).trim();
}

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
  const serverMessage = error.payload?.error?.message;
  let message;

  if (!error.status) {
    message = error.message === "The API endpoint is not configured."
      ? error.message
      : "We couldn't reach the service. Check your connection and try again.";
  } else if (error.status >= 500) {
    message = "The service is temporarily unavailable. Please try again in a moment.";
  } else if (error.status === 429) {
    message = "Too many requests. Please wait a moment and try again.";
  } else if (error.status === 413) {
    message = "That file is too large. Please choose a smaller PDF.";
  } else if (error.status === 415) {
    message = "That file type isn't supported. Please choose a PDF.";
  } else if (error.status === 404) {
    message = serverMessage || "We couldn't find what you requested. Refresh and try again.";
  } else if (error.status === 400 || error.status === 422) {
    message = serverMessage || "Some information is invalid. Check the form and try again.";
  } else if (error.status === 401 || error.status === 403) {
    message = "You don't have permission to do that.";
  } else {
    message = "Something went wrong. Please try again.";
  }

  return {
    type: "error",
    message,
  };
}

function Status({ value }) {
  if (!value.message) return null;
  return (
    <div className={`status ${value.type}`} role="status">
      <p>{userText(value.message)}</p>
    </div>
  );
}

function SourceDetail({ label, value, children }) {
  if (value === undefined || value === null || value === "") return null;
  return (
    <>
      <dt>{label}</dt>
      <dd>{children || String(value)}</dd>
    </>
  );
}

export default function App() {
  const apiUrl = DEFAULT_URL;
  const [games, setGames] = useState([]);
  const [gamesStatus, setGamesStatus] = useState({});
  const [gameName, setGameName] = useState("");
  const [query, setQuery] = useState("");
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
    else setGamesStatus({ type: "error", message: "The API endpoint is not configured." });
    // Load once on startup from the build-time API configuration.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const askQuestion = async (event) => {
    event.preventDefault();
    setChatStatus({ type: "loading", message: "Consulting the rulebook…" });
    setAnswer(null);
    try {
      const body = { game_name: gameName, query, use_retrieval: true };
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
    const optional = ["source_url", "source_version", "language"];
    optional.forEach((key) => {
      const value = fields.get(key)?.trim();
      if (value) metadata[key] = value;
    });
    const file = fields.get("file");
    const contentType = file.type || "application/pdf";
    try {
      const upload = await apiRequest(apiUrl, "/v1/documents", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: file.name, content_type: contentType }),
      });
      const uploadResponse = await fetch(upload.upload_url, {
        method: "PUT",
        headers: upload.upload_headers,
        body: file,
      });
      if (!uploadResponse.ok) {
        throw new EndpointError(uploadResponse.status, {}, await uploadResponse.text());
      }
      const data = await apiRequest(
        apiUrl,
        `/v1/documents/${encodeURIComponent(upload.document_id)}/ingestion`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ metadata, filename: file.name, content_type: contentType }),
        },
      );
      form.reset();
      setUploadStatus({
        type: "loading",
        message: "Processing rulebook…",
      });
      const result = await waitForDocumentProcessing(
        apiUrl,
        data.document_id,
        (status) => setUploadStatus({
          type: "loading",
          message: `Processing rulebook (${status.status})…`,
        }),
      );
      if (result.status === "succeeded") {
        setUploadStatus({
          type: "success",
          message: "Rulebook ready.",
        });
      } else {
        setUploadStatus({
          type: "error",
          message: "We couldn't process that rulebook. Check the PDF and try again.",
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

      <div className="connection" aria-live="polite">
        <span className="connection-label">Rules library</span>
        <Status value={gamesStatus} />
      </div>

      <section className="grid">
        <article className="card ruling-card">
          <span className="card-number">01</span>
          <h2>Ask for a ruling</h2>
          <p className="muted">Choose a game and describe the disagreement.</p>
          <form onSubmit={askQuestion}>
            <label htmlFor="gameName">Game</label>
            {games.length ? (
              <select id="gameName" value={gameName} onChange={(e) => setGameName(e.target.value)} required>
                {games.map((game) => <option key={game} value={game}>{userText(game)}</option>)}
              </select>
            ) : (
              <input id="gameName" value={gameName} onChange={(e) => setGameName(e.target.value)} placeholder="Catan" required />
            )}
            <label htmlFor="query">Question</label>
            <textarea id="query" rows="5" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Can I buy a development card after trading with another player?" required />
            <button type="submit" disabled={chatStatus.type === "loading"}>Ask the arbiter</button>
            <Status value={chatStatus} />
          </form>

          {answer && (
            <div className="answer">
              <span className="stamp">RULING</span>
              <p>{bodyText(answer.answer)}</p>
              {answer.sources?.length > 0 && <section className="sources" aria-labelledby="sources-heading">
                <div className="sources-heading">
                  <span>Rulebook references</span>
                  <h3 id="sources-heading">Sources</h3>
                </div>
                {answer.sources.map((source, index) => (
                  <blockquote key={`${source.source_title}-${index}`}>
                    <div className="source-header">
                      <span className="source-number">{String(index + 1).padStart(2, "0")}</span>
                      <strong>
                        {sourceUrl(source.source_url) ? (
                          <a
                            className="source-title-link"
                            href={sourceUrl(source.source_url)}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {userText(source.source_title)} ↗
                          </a>
                        ) : userText(source.source_title)}
                      </strong>
                      {source.page && <span className="source-page">Page {userText(source.page)}</span>}
                    </div>
                    <dl className="source-metadata">
                      <SourceDetail label="Authority" value={source.authority}>
                        {String(source.authority ?? "").replace(/^./u, (letter) => letter.toLocaleUpperCase())}
                      </SourceDetail>
                      <SourceDetail label="Version" value={source.source_version} />
                      <SourceDetail label="Document ID" value={source.document_id} />
                    </dl>
                    {source.section && (
                      <div className="source-section">
                        <span>Section</span>
                        <strong>{sectionText(source.section)}</strong>
                      </div>
                    )}
                    {source.excerpt && <p>{excerptText(source.excerpt, sectionText(source.section))}</p>}
                  </blockquote>
                ))}
              </section>}
            </div>
          )}
        </article>

        <article className="card upload-card">
          <span className="card-number">02</span>
          <h2>Add a rulebook</h2>
          <p className="muted">Upload a PDF and its source details. This page will wait until processing finishes.</p>
          <form onSubmit={uploadDocument}>
            <label htmlFor="uploadGame">Game name</label>
            {games.length ? (
              <select id="uploadGame" name="game_name" defaultValue="" required>
                <option value="" disabled>Select a game</option>
                {games.map((game) => <option key={game} value={game}>{userText(game)}</option>)}
              </select>
            ) : (
              <input id="uploadGame" name="game_name" placeholder="Game title" required />
            )}
            <label htmlFor="sourceTitle">Source title</label>
            <input id="sourceTitle" name="source_title" placeholder="Official Rulebook" required />
            <div className="two-col">
              <div><label htmlFor="authority">Authority</label><select id="authority" name="authority"><option value="official">Official</option><option value="unofficial">Unofficial</option></select></div>
              <div><label htmlFor="language">Language</label><input id="language" name="language" defaultValue="en" /></div>
            </div>
            <label htmlFor="version">Version</label>
            <input id="version" name="source_version" placeholder="Optional" />
            <label htmlFor="sourceUrl">Source URL</label>
            <input id="sourceUrl" name="source_url" type="url" placeholder="https://… (optional)" />
            <label className="file-picker" htmlFor="file"><span>Choose PDF</span><input id="file" name="file" type="file" accept="application/pdf,.pdf" required /></label>
            <button type="submit" disabled={uploading}>{uploading ? "Processing…" : "Upload rulebook"}</button>
            <Status value={uploadStatus} />
          </form>
        </article>
      </section>
      <footer>Board Game Arbiter</footer>
    </main>
  );
}
