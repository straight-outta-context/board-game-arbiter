"""Shared setup for the data pipeline tests. No AWS access is needed."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# The same packages the Lambda ZIP contains: the ingest code, the handlers and the model.
for path in (ROOT / "data_pipeline" / "src", ROOT / "data_pipeline", ROOT / "model"):
    sys.path.insert(0, str(path))

# processor_handler creates its boto3 client on import, which needs a region.
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")


def make_pdf(lines):
    """Build a one-page PDF with one text line per entry, readable by pypdf."""
    ops = [b"BT /F1 12 Tf 72 720 Td 14 TL"]
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(b"(" + escaped.encode("latin-1") + b") Tj T*")
    ops.append(b"ET")
    stream = b"\n".join(ops)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


RULES_LINES = [
    "Setup: place the robber on the desert hex.",
    "Each player rolls the dice and collects resources from matching hexes.",
]


class FakeS3:
    """Stands in for the processor's S3 client, backed by a dict of key -> bytes."""

    def __init__(self, objects=None):
        self.objects = dict(objects or {})

    def download_file(self, bucket, key, path):
        Path(path).write_bytes(self.objects[key])

    def upload_file(self, path, bucket, key):
        self.objects[key] = Path(path).read_bytes()


@pytest.fixture
def pipeline_env(monkeypatch):
    monkeypatch.setenv("BGA_BUCKET", "test-bucket")
    for name in ("BGA_RAW_PREFIX", "BGA_EXTRACTED_PREFIX", "BGA_CHUNKS_PREFIX",
                 "BGA_CHUNK_SIZE", "BGA_CHUNK_OVERLAP"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_s3(monkeypatch, pipeline_env):
    from lambda_handlers import processor_handler

    s3 = FakeS3({"raw/doc_test.pdf": make_pdf(RULES_LINES)})
    monkeypatch.setattr(processor_handler, "s3", s3)
    return s3


def processor_event(**overrides):
    """A valid processor input, shaped like what POST /v1/documents sends."""
    event = {
        "document_id": "doc_test",
        "raw_bucket": "test-bucket",
        "raw_key": "raw/doc_test.pdf",
        "metadata": {
            "game_name": "Catan",
            "game_id": "catan",
            "source_id": "doc_test",
            "authority": "official",
            "source_title": "Catan Rules",
        },
    }
    event.update(overrides)
    return event
