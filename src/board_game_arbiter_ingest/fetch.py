"""Fetch an explicitly approved manifest URL without crawling or redirects."""

from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .models import Source

MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "Redirect blocked; approve the destination URL in the manifest", headers, fp)


def fetch_approved_source(source: Source, manifest_dir: Path) -> Path:
    """Download one approved source URL to its configured local path.

    Redirects are rejected so no unlisted destination is fetched implicitly.
    To follow a redirect, add the final URL as the manifest's approved URL.
    """
    if not source.approved or not source.fetch_enabled:
        raise ValueError(f"Source {source.source_id!r} is not enabled for URL fetching.")
    target = Path(source.local_path)
    if not target.is_absolute():
        target = manifest_dir / target
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)

    request = Request(
        source.url,
        headers={"User-Agent": "BoardGameArbiterIngest/0.1", "Accept": "text/html,application/xhtml+xml"},
    )
    opener = build_opener(_RejectRedirects())
    with opener.open(request, timeout=30) as response:
        content_type = response.headers.get_content_type().lower()
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise ValueError(f"Expected HTML for {source.source_id!r}; server returned {content_type}.")
        declared_length = response.headers.get("Content-Length")
        if declared_length and int(declared_length) > MAX_DOWNLOAD_BYTES:
            raise ValueError(f"HTML page exceeds the {MAX_DOWNLOAD_BYTES}-byte download limit.")
        content = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(content) > MAX_DOWNLOAD_BYTES:
            raise ValueError(f"HTML page exceeds the {MAX_DOWNLOAD_BYTES}-byte download limit.")

    target.write_bytes(content)
    return target
