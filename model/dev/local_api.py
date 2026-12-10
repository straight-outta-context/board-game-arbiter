"""Run the API on this computer, for the frontend or curl.

Run from the model/ folder:

    python -m dev.local_api            # http://localhost:8000

In AWS, API Gateway turns each web request into an "event" and passes it to
a Lambda handler. This file does the same job locally: it builds that event
and calls the real handlers in api/gateway/src, unchanged. Bedrock and the
vector index are still the real ones, reached with your AWS credentials.

Nothing here is deployed: Terraform packages only api/gateway/src and
model/arbiter.
"""

import argparse
import base64
import logging
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "api" / "gateway" / "src"))

from app import lambda_handler  # noqa: E402  (needs the path line above)

from arbiter import config  # noqa: E402

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "content-type",
}


class Handler(BaseHTTPRequestHandler):
    def to_event(self):
        """Build the event API Gateway (HTTP API, payload format 2.0) would send."""
        path, _, query = self.path.partition("?")
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        is_text = "json" in (self.headers.get("Content-Type") or "")
        if not raw:
            body = None
        elif is_text:
            body = raw.decode("utf-8", errors="replace")
        else:  # file uploads arrive base64-encoded, as they do from API Gateway
            body = base64.b64encode(raw).decode("ascii")
        return {
            "routeKey": f"{self.command} {path}",
            "rawPath": path,
            "headers": {name.lower(): value for name, value in self.headers.items()},
            "queryStringParameters": dict(parse_qsl(query)) or None,
            "body": body,
            "isBase64Encoded": bool(raw) and not is_text,
        }

    def handle_request(self):
        result = lambda_handler(self.to_event(), None)
        body = (result.get("body") or "").encode("utf-8")
        self.send_response(result["statusCode"])
        headers = {name.lower(): value for name, value in CORS.items()}
        headers.update({name.lower(): value for name, value in result.get("headers", {}).items()})
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = handle_request

    def do_OPTIONS(self):
        """The browser's permission check before a cross-site POST."""
        self.send_response(204)
        for name, value in CORS.items():
            self.send_header(name, value)
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description="Serve the API locally.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    # Show the arbiter's monitoring log line in the terminal.
    show = logging.StreamHandler()
    show.setFormatter(logging.Formatter("LOG  %(message)s"))
    logging.getLogger("arbiter").addHandler(show)
    print(f"Serving http://localhost:{args.port}  "
          f"(index: {config.VECTOR_BUCKET}/{config.VECTOR_INDEX})  Ctrl+C to stop")
    ThreadingHTTPServer(("localhost", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
