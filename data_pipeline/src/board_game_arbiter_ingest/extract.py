"""Extract text blocks from PDFs, local HTML, and plain-text exports."""

from html.parser import HTMLParser
from pathlib import Path
import re

from .models import TextBlock
from .normalize import normalize_text


class PdfPermissionError(ValueError):
    """Raised when an encrypted PDF requires a non-empty password."""


def extract_file(path: Path) -> list[TextBlock]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in {".html", ".htm"}:
        return extract_html(path)
    if suffix == ".txt":
        return extract_text_file(path)
    raise ValueError(f"Unsupported input type {suffix!r}; expected PDF, HTML, or TXT.")


def extract_text_file(path: Path) -> list[TextBlock]:
    """Read plain text, retaining conventional PDF page markers when present."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    page_marker = re.compile(r"^\s*-{3,}\s*PDF\s+page\s+(\d+)\s*-{3,}\s*$", re.IGNORECASE)
    has_markers = any(page_marker.match(line) for line in lines)
    blocks: list[TextBlock] = []
    section: str | None = None
    page_number: int | None = None
    page_lines: list[str] = []

    def flush_page() -> None:
        nonlocal section
        paragraph: list[str] = []

        def flush_paragraph() -> None:
            text = normalize_text("\n".join(paragraph))
            if text:
                blocks.append(TextBlock(text=text, section=section, page=page_number))
            paragraph.clear()

        for line_index, raw_line in enumerate(page_lines):
            line = normalize_text(raw_line)
            if not line:
                flush_paragraph()
                continue
            if _is_spaced_display_artifact(line):
                continue
            if _looks_like_plain_text_heading(line, page_lines, line_index):
                flush_paragraph()
                section = line
                blocks.append(TextBlock(text=line, section=section, page=page_number))
            else:
                paragraph.append(line)
        flush_paragraph()
        page_lines.clear()

    for line in lines:
        match = page_marker.match(line)
        if match:
            if page_lines:
                flush_page()
            page_number = int(match.group(1))
            continue
        # When page markers are present, skip any extraction notes before page 1.
        if has_markers and page_number is None:
            continue
        page_lines.append(line)
    if page_lines:
        flush_page()
    return blocks


def extract_pdf(path: Path) -> list[TextBlock]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("PDF extraction requires pypdf; install the project requirements first.") from exc
    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        if not reader.decrypt(""):
            raise PdfPermissionError(
                "This PDF requires a password to open. The pipeline can process encrypted "
                "PDFs that open with a blank password, but not password-protected PDFs."
            )

    blocks: list[TextBlock] = []
    section: str | None = None
    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        paragraph_lines: list[str] = []

        def flush() -> None:
            text = normalize_text("\n".join(paragraph_lines))
            if text:
                blocks.append(TextBlock(text=text, section=section, page=page_number))
            paragraph_lines.clear()

        for raw_line in page_text.splitlines():
            line = normalize_text(raw_line)
            if not line:
                flush()
                continue
            if _looks_like_heading(line):
                flush()
                section = line
                blocks.append(TextBlock(text=line, section=section, page=page_number))
            else:
                paragraph_lines.append(line)
        flush()
    return blocks


class _HTMLTextParser(HTMLParser):
    BLOCK_TAGS = {"p", "li", "dt", "dd", "div", "section", "article", "blockquote"}
    HEADING_TAGS = {f"h{i}" for i in range(1, 7)}
    SKIP_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[TextBlock] = []
        self.stack: list[str] = []
        self.current_tag: str | None = None
        self.current: list[str] = []
        self.section: str | None = None
        self.skip_depth = 0
        self.skip_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self.stack.append(tag)
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
            self.skip_tags.append(tag)
        if self.skip_depth:
            return
        if tag in self.HEADING_TAGS:
            self._flush()
            self.current_tag = tag
        elif tag in self.BLOCK_TAGS:
            self._flush()
            self.current_tag = tag
        elif tag == "br" and self.current:
            self.current.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip_depth:
            if self.skip_tags and self.skip_tags[-1] == tag:
                self.skip_tags.pop()
                self.skip_depth -= 1
            if self.stack:
                self.stack.pop()
            return
        if tag in self.HEADING_TAGS | self.BLOCK_TAGS:
            self._flush()
        if self.stack:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if not self.skip_depth and data.strip():
            self.current.append(data)

    def _flush(self) -> None:
        text = normalize_text("".join(self.current))
        if not text:
            self.current.clear()
            self.current_tag = None
            return
        if self.current_tag in self.HEADING_TAGS:
            self.section = text
            question_heading = text.rstrip().endswith("?")
            self.blocks.append(
                TextBlock(
                    text=text,
                    section=text,
                    keep_together=True,
                    kind="faq_heading" if question_heading else "heading",
                )
            )
        else:
            # dt/dd pairs are a common FAQ representation. Keeping each as a
            # separate atomic block lets the chunker join a question to answer.
            is_faq_term = self.current_tag == "dt"
            kind = "faq_question" if self.current_tag == "dt" else "faq_answer" if self.current_tag == "dd" else None
            self.blocks.append(TextBlock(text=text, section=self.section, keep_together=is_faq_term, kind=kind))
        self.current.clear()
        self.current_tag = None


def extract_html(path: Path) -> list[TextBlock]:
    parser = _HTMLTextParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    parser.close()
    parser._flush()
    return _combine_faq_blocks(parser.blocks)


def _combine_faq_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    """Keep a question heading and its answer content in one atomic block."""
    combined: list[TextBlock] = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        if block.kind == "faq_heading":
            parts = [block.text]
            end = index + 1
            while end < len(blocks) and blocks[end].section == block.section and blocks[end].kind != "heading":
                parts.append(blocks[end].text)
                end += 1
            combined.append(TextBlock("\n".join(parts), block.section, block.page, True))
            index = end
            continue
        if block.kind == "faq_question":
            parts = [block.text]
            end = index + 1
            while end < len(blocks) and blocks[end].kind == "faq_answer":
                parts.append(blocks[end].text)
                end += 1
            combined.append(TextBlock("\n".join(parts), block.section, block.page, True))
            index = end
            continue
        combined.append(block)
        index += 1
    return combined


def _looks_like_heading(line: str) -> bool:
    if len(line) > 100 or len(line.split()) > 14:
        return False
    if re.search(r"[.!?;:]$", line) or len(line) < 3:
        return False
    letters = [char for char in line if char.isalpha()]
    numbered = re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z]", line)
    return bool(letters) and (line.isupper() or line.istitle() or numbered is not None)


def _looks_like_plain_text_heading(line: str, lines: list[str], index: int) -> bool:
    """Use a high-precision rule for text exports, which often contain layout labels."""
    numbered = re.match(r"^\d+(?:\.\d+)+[.)]?\s+[A-Z]", line)
    before_blank = index == 0 or not lines[index - 1].strip()
    letters = [char for char in line if char.isalpha()]
    uppercase_heading = (
        before_blank
        and len(line) >= 5
        and len(line.split()) <= 8
        and bool(letters)
        and line.isupper()
        and not _has_multiple_single_letter_tokens(line)
    )
    return numbered is not None or uppercase_heading


def _is_spaced_display_artifact(line: str) -> bool:
    """Drop decorative letter spacing found in PDF title-page text exports."""
    return _has_multiple_single_letter_tokens(line)


def _has_multiple_single_letter_tokens(line: str) -> bool:
    return sum(1 for token in line.split() if len(token) == 1 and token.isalpha()) >= 2
