import json

import pytest

from conftest import make_pdf, processor_event
from lambda_handlers.processor_handler import lambda_handler


def read_jsonl(data):
    return [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def test_processes_raw_pdf_into_extracted_and_chunks(fake_s3):
    result = lambda_handler(processor_event(), None)

    assert result == {
        "document_id": "doc_test",
        "status": "chunked",
        "extracted_block_count": result["extracted_block_count"],
        "chunk_count": result["chunk_count"],
        "bucket": "test-bucket",
        "extracted_key": "extracted/doc_test.jsonl",
        "chunks_key": "chunks/doc_test.jsonl",
    }
    assert result["extracted_block_count"] >= 1
    assert result["chunk_count"] >= 1

    chunks = read_jsonl(fake_s3.objects["chunks/doc_test.jsonl"])
    assert len(chunks) == result["chunk_count"]
    text = " ".join(chunk["text"] for chunk in chunks)
    assert "robber on the desert" in text
    assert all(chunk["metadata"]["document_id"] == "doc_test" for chunk in chunks)
    assert all(chunk["metadata"]["game_id"] == "catan" for chunk in chunks)
    assert len(read_jsonl(fake_s3.objects["extracted/doc_test.jsonl"])) == result["extracted_block_count"]


@pytest.mark.parametrize(
    "raw_key,content,expected_text",
    [
        ("raw/doc_test.txt", b"SETUP\n\nEach player begins with two settlements.", "two settlements"),
        (
            "raw/doc_test.html",
            b"<html><body><h1>Setup</h1><p>Each player begins with two settlements.</p></body></html>",
            "two settlements",
        ),
    ],
)
def test_processes_text_and_html_documents(fake_s3, raw_key, content, expected_text):
    fake_s3.objects[raw_key] = content

    result = lambda_handler(processor_event(raw_key=raw_key), None)

    assert result["extracted_block_count"] >= 1
    assert result["chunk_count"] >= 1
    chunks = read_jsonl(fake_s3.objects["chunks/doc_test.jsonl"])
    assert expected_text in " ".join(chunk["text"] for chunk in chunks)


def test_document_id_from_event_overrides_metadata(fake_s3):
    event = processor_event()
    event["metadata"]["document_id"] = "something_else"
    lambda_handler(event, None)
    chunks = read_jsonl(fake_s3.objects["chunks/doc_test.jsonl"])
    assert {chunk["metadata"]["document_id"] for chunk in chunks} == {"doc_test"}


def test_uses_configured_prefixes(fake_s3, monkeypatch):
    monkeypatch.setenv("BGA_RAW_PREFIX", "incoming")
    monkeypatch.setenv("BGA_EXTRACTED_PREFIX", "out/text/")
    monkeypatch.setenv("BGA_CHUNKS_PREFIX", "/out/chunks")
    fake_s3.objects["incoming/doc_test.pdf"] = fake_s3.objects["raw/doc_test.pdf"]

    result = lambda_handler(processor_event(raw_key="incoming/doc_test.pdf"), None)

    assert result["extracted_key"] == "out/text/doc_test.jsonl"
    assert result["chunks_key"] == "out/chunks/doc_test.jsonl"
    assert "out/chunks/doc_test.jsonl" in fake_s3.objects


def test_chunk_size_setting_splits_long_documents(fake_s3, monkeypatch):
    long_lines = [f"Rule {n}: a player may trade resources with the bank at four to one." for n in range(40)]
    fake_s3.objects["raw/doc_test.pdf"] = make_pdf(long_lines)
    monkeypatch.setenv("BGA_CHUNK_SIZE", "300")
    monkeypatch.setenv("BGA_CHUNK_OVERLAP", "50")

    result = lambda_handler(processor_event(), None)

    assert result["chunk_count"] > 1
    chunks = read_jsonl(fake_s3.objects["chunks/doc_test.jsonl"])
    assert all(len(chunk["text"]) <= 300 for chunk in chunks)


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"document_id": ""}, "document_id"),
        ({"document_id": "../etc"}, "document_id"),
        ({"document_id": "has space"}, "document_id"),
        ({"metadata": None}, "metadata"),
        ({"metadata": "catan"}, "metadata"),
        ({"raw_bucket": "other-bucket"}, "raw_bucket"),
        ({"raw_key": "chunks/doc_test.pdf"}, "raw_key"),
        ({"raw_key": "raw/../chunks/doc_test.pdf"}, "raw_key"),
        ({"raw_key": ""}, "raw_key"),
    ],
)
def test_rejects_invalid_input(fake_s3, overrides, message):
    with pytest.raises(ValueError, match=message):
        lambda_handler(processor_event(**overrides), None)
    assert "chunks/doc_test.jsonl" not in fake_s3.objects


@pytest.mark.parametrize("missing", ["game_id", "source_id", "source_title", "authority"])
def test_rejects_metadata_missing_required_fields(fake_s3, missing):
    event = processor_event()
    del event["metadata"][missing]
    with pytest.raises(ValueError, match=missing):
        lambda_handler(event, None)


def test_missing_raw_object_raises(fake_s3):
    with pytest.raises(KeyError):
        lambda_handler(processor_event(raw_key="raw/not_uploaded.pdf"), None)
