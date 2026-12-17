import { spawn } from "node:child_process";
import { once } from "node:events";
import process from "node:process";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const HOST = "127.0.0.1";
const PORT = 5173;
const APP_URL = `http://${HOST}:${PORT}`;
const DEMO_API_URL = "http://demo.local";
const headless = process.argv.includes("--headless");
const FIRST_QUESTION = "Can I trade four ore for one brick with the bank?";
const SECOND_QUESTION =
  "Does my road still count toward Longest Road if another player builds a settlement in the middle of it?";
const CATAN_RULEBOOK_SOURCE = {
  source_name: "CATAN Official Rulebook",
  authority: "official",
  source_title: "CATAN: The Game Rulebook",
  source_type: "official_rulebook",
  source_url:
    "https://www.catan.com/sites/default/files/2025-03/CN3081%20CATAN%E2%80%93The%20Game%20Rulebook%20secure%20%281%29.pdf",
  source_version: "2025-04; 6th Edition",
};

const delay = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

async function waitForFrontend(server) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (server.exitCode !== null) {
      throw new Error(`The frontend stopped before it was ready (exit ${server.exitCode}).`);
    }
    try {
      const response = await fetch(APP_URL);
      if (response.ok) {
        // Give an attempted duplicate server time to report its port-lock failure.
        await delay(250);
        if (server.exitCode !== null) {
          throw new Error(`The frontend stopped before it was ready (exit ${server.exitCode}).`);
        }
        return;
      }
    } catch {
      // Vite is still starting.
    }
    await delay(250);
  }
  throw new Error(`The frontend did not start at ${APP_URL}.`);
}

async function launchBrowser() {
  const options = { headless, slowMo: headless ? 0 : 140 };
  const attempts = [
    ["Playwright Chromium", {}],
    ["Google Chrome", { channel: "chrome" }],
    ["Microsoft Edge", { channel: "msedge" }],
  ];

  let lastError;
  for (const [name, browserOptions] of attempts) {
    try {
      return await chromium.launch({ ...options, ...browserOptions });
    } catch (error) {
      lastError = error;
      console.warn(`Could not launch ${name}; trying the next browser.`);
    }
  }
  throw new Error(
    `No supported browser could be launched. Run "npx playwright install chromium" and try again.\n${lastError}`,
  );
}

function json(route, body) {
  return route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

const server = spawn(
  process.execPath,
  [
    fileURLToPath(new URL("../node_modules/vite/bin/vite.js", import.meta.url)),
    "--host",
    HOST,
    "--port",
    String(PORT),
    "--strictPort",
  ],
  {
    cwd: new URL("..", import.meta.url),
    env: { ...process.env, VITE_API_BASE_URL: DEMO_API_URL },
    stdio: ["ignore", "pipe", "pipe"],
  },
);

server.stdout.on("data", (chunk) => process.stdout.write(chunk));
server.stderr.on("data", (chunk) => process.stderr.write(chunk));

let browser;
try {
  console.log("Starting the Board Game Arbiter offline demo...");
  await waitForFrontend(server);
  browser = await launchBrowser();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  let documentStatusChecks = 0;

  await page.route(`${DEMO_API_URL}/**`, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;

    if (request.method() === "GET" && path === "/v1/games") {
      await delay(650);
      return json(route, { games: ["Catan", "Carcassonne", "Ticket to Ride"] });
    }

    if (request.method() === "POST" && path === "/v1/documents") {
      await delay(900);
      return json(route, {
        document_id: "doc_demo_rulebook",
        status: "awaiting_upload",
        upload_url: `${DEMO_API_URL}/uploads/doc_demo_rulebook.pdf`,
        upload_headers: { "Content-Type": "application/pdf" },
        expires_in: 300,
      });
    }

    if (request.method() === "PUT" && path === "/uploads/doc_demo_rulebook.pdf") {
      await delay(900);
      return route.fulfill({ status: 200, body: "" });
    }

    if (request.method() === "POST" && path === "/v1/documents/doc_demo_rulebook/ingestion") {
      await delay(900);
      return json(route, { document_id: "doc_demo_rulebook", status: "processing" });
    }

    if (request.method() === "GET" && path === "/v1/documents/doc_demo_rulebook") {
      documentStatusChecks += 1;
      await delay(900);
      const finished = documentStatusChecks > 1;
      return json(route, {
        document_id: "doc_demo_rulebook",
        status: finished ? "succeeded" : "running",
        finished,
      });
    }

    if (request.method() === "POST" && path === "/v1/chat") {
      await delay(1500);
      const requestBody = request.postDataJSON();

      if (requestBody.query === SECOND_QUESTION) {
        return json(route, {
          request_id: "req_demo_2",
          conversation_id: requestBody.conversation_id || "conv_demo",
          game_name: requestBody.game_name,
          answer:
            "No. The other player's settlement interrupts your continuous road. Your roads remain on the board, but the sections on either side are counted separately for Longest Road.",
          sources: [
            {
              ...CATAN_RULEBOOK_SOURCE,
              page: 9,
              section: "Longest Road",
              excerpt:
                "If your road network is interrupted by another player's settlement or city, you may no longer count the interrupted road as one continuous route.",
            },
          ],
        });
      }

      return json(route, {
        request_id: "req_demo_1",
        conversation_id: "conv_demo",
        game_name: requestBody.game_name,
        answer:
          "Yes. You may trade four ore for one brick with the bank. This is the standard 4:1 maritime trade and does not require a harbor.",
        sources: [
          {
            ...CATAN_RULEBOOK_SOURCE,
            page: 7,
            section: "Maritime Trade",
            excerpt:
              "On your turn, you can always trade at 4:1 by returning four resource cards of the same type to the supply and taking one resource card of your choice.",
          },
        ],
      });
    }

    return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  });

  console.log("Opening the frontend and loading the dummy rules library...");
  await page.goto(APP_URL, { waitUntil: "networkidle" });
  await page.getByText("3 games available").waitFor();

  console.log("Asking a rules question in the visible frontend...");
  await page.getByLabel("Game", { exact: true }).selectOption("Catan");
  await page.getByLabel("Question").click();
  await page.getByLabel("Question").pressSequentially(FIRST_QUESTION, {
    delay: headless ? 0 : 45,
  });
  await delay(headless ? 0 : 600);
  await page.getByRole("button", { name: "Ask the arbiter" }).click();
  await page.getByText("Ruling ready").waitFor();
  const firstCitation = page.getByRole("blockquote").first();
  await firstCitation.getByRole("link", { name: "CATAN: The Game Rulebook ↗" }).waitFor();
  await firstCitation.getByText("Official", { exact: true }).waitFor();
  await firstCitation.getByText("2025-04; 6th Edition", { exact: true }).waitFor();
  if (await page.getByText("Source name", { exact: true }).count()) {
    throw new Error("The demo displayed the hidden Source name field.");
  }
  if (await page.getByText("Source type", { exact: true }).count()) {
    throw new Error("The demo displayed the hidden Source type field.");
  }
  await page.locator(".answer").scrollIntoViewIfNeeded();

  console.log("First result is visible. Adding a demo rulebook...");
  await page.getByLabel("Game name").selectOption("Catan");
  await delay(headless ? 0 : 700);
  await page.getByLabel("Source title").click();
  await page.getByLabel("Source title").pressSequentially("Demo Catan Supplement", {
    delay: headless ? 0 : 55,
  });
  await delay(headless ? 0 : 700);
  await page.getByLabel("Version").click();
  await page.getByLabel("Version").pressSequentially("Demo 1.0", {
    delay: headless ? 0 : 70,
  });
  await delay(headless ? 0 : 700);
  await page.getByLabel("Source URL").click();
  await page.getByLabel("Source URL").pressSequentially("https://www.catan.com/faq/catan", {
    delay: headless ? 0 : 35,
  });
  await delay(headless ? 0 : 700);
  await page.getByLabel("Choose PDF").setInputFiles({
    name: "demo-catan-supplement.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("Offline demo placeholder"),
  });
  await delay(headless ? 0 : 1_500);
  await page.getByRole("button", { name: "Upload rulebook" }).click();
  await page.getByText("Rulebook ready.", { exact: true }).waitFor();
  console.log("The demo rulebook is ready.");

  console.log("Asking a second rules question...");
  await page.getByLabel("Question").fill("");
  await page.getByLabel("Question").pressSequentially(SECOND_QUESTION, {
    delay: headless ? 0 : 45,
  });
  await delay(headless ? 0 : 600);
  await page.getByRole("button", { name: "Ask the arbiter" }).click();
  await page.getByText("Ruling ready").waitFor();
  await page.getByText("No. The other player's settlement interrupts your continuous road.", {
    exact: false,
  }).waitFor();
  await page.locator(".answer").scrollIntoViewIfNeeded();

  console.log("Second demo result is visible in the browser.");
  if (headless) {
    await browser.close();
  } else {
    console.log("Close the browser window to stop the demo.");
    await new Promise((resolve) => browser.once("disconnected", resolve));
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
} finally {
  if (browser?.isConnected()) await browser.close();
  if (server.exitCode === null) {
    server.kill();
    await Promise.race([once(server, "exit"), delay(2_000)]);
  }
}
