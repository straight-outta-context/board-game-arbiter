"""Split extracted blocks into deterministic, provenance-rich JSONL records."""

import hashlib

from .models import ChunkingConfig, DocumentMetadata, TextBlock
from .normalize import normalize_text


def make_chunks(
    blocks: list[TextBlock], metadata: DocumentMetadata, config: ChunkingConfig
) -> list[dict]:
    chunks: list[dict] = []
    current_text = ""
    current_section: str | None = None
    current_page: int | None = None

    def flush() -> None:
        nonlocal current_text
        text = normalize_text(current_text)
        if not text:
            return
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        index = len(chunks) + 1
        identity = hashlib.sha256(
            f"{metadata.document_id}\0{metadata.game_id}\0{metadata.edition_id}\0{metadata.expansion_id}\0{metadata.source_id}\0{index}\0{digest}".encode("utf-8")
        ).hexdigest()[:24]
        chunks.append(
            {
                "schema_version": "1.0",
                "chunk_id": identity,
                "text": text,
                "metadata": {
                    **metadata.as_dict(),
                    "section": current_section,
                    "page": current_page,
                    "chunk_index": index,
                    "content_sha256": digest,
                },
            }
        )
        current_text = ""

    for block in blocks:
        text = normalize_text(block.text)
        if not text:
            continue
        section = block.section or current_section
        # Keep a chunk within one heading and one page for reliable citations.
        if current_text and (section != current_section or block.page != current_page):
            flush()
        current_section = section
        current_page = block.page
        addition = f"\n\n{text}" if current_text else text
        if current_text and len(current_text) + len(addition) > config.chunk_size:
            previous = current_text
            flush()
            overlap = _overlap(previous, config.chunk_overlap)
            current_text = f"{overlap}\n\n{text}" if overlap else text
        elif not current_text and len(text) > config.chunk_size and not block.keep_together:
            parts = _split_long_text(text, config.chunk_size, config.chunk_overlap)
            for part in parts[:-1]:
                current_text = part
                flush()
            current_text = parts[-1]
        else:
            current_text += addition
    flush()
    return chunks


def _split_long_text(text: str, size: int, overlap: int) -> list[str]:
    words = text.split()
    parts: list[str] = []
    start = 0
    while start < len(words):
        end = start
        candidate = ""
        while end < len(words):
            next_text = (candidate + " " + words[end]).strip()
            if len(next_text) > size and candidate:
                break
            candidate = next_text
            end += 1
            if len(candidate) >= size:
                break
        parts.append(candidate)
        if end >= len(words):
            break
        start = max(start + 1, end - _overlap_word_count(candidate, overlap))
    return parts


def _overlap(text: str, overlap: int) -> str:
    if overlap <= 0:
        return ""
    words = text.split()
    result: list[str] = []
    for word in reversed(words):
        candidate = " ".join(reversed([*result, word]))
        if result and len(candidate) > overlap:
            break
        result.append(word)
    return " ".join(reversed(result))


def _overlap_word_count(text: str, overlap: int) -> int:
    if overlap <= 0:
        return 0
    count = 0
    size = 0
    for word in reversed(text.split()):
        added = len(word) + (1 if count else 0)
        if count and size + added > overlap:
            break
        count += 1
        size += added
    return count
