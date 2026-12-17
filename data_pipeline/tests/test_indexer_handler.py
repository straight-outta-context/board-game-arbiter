import json

import pytest

from lambda_handlers import indexer_handler


def chunk(chunk_id, game_id="catan"):
    return {
        "chunk_id": chunk_id,
        "text": f"text of {chunk_id}",
        "metadata": {"game_id": game_id, "authority": "official", "source_title": "Rules"},
    }


@pytest.fixture
def indexed(monkeypatch, pipeline_env):
    """Fake the S3 read and the index write, and record what the handler did."""
    calls = {"paths": [], "written": []}
    files = {"s3://test-bucket/chunks/doc_test.jsonl": [chunk("c1"), chunk("c2")]}

    def fake_read_chunks(path):
        calls["paths"].append(path)
        return iter(files.get(path, []))

    def fake_index_chunks(chunks):
        chunks = list(chunks)
        calls["written"].extend(chunks)
        return len(chunks)

    monkeypatch.setattr(indexer_handler, "read_chunks", fake_read_chunks)
    monkeypatch.setattr(indexer_handler, "index_chunks", fake_index_chunks)
    return calls


def event(**overrides):
    value = {"document_id": "doc_test", "bucket": "test-bucket", "chunks_key": "chunks/doc_test.jsonl"}
    value.update(overrides)
    return value


def test_indexes_only_this_documents_chunk_file(indexed):
    result = indexer_handler.lambda_handler(event(), None)
    assert result == {"document_id": "doc_test", "status": "indexed", "indexed_count": 2}
    assert indexed["paths"] == ["s3://test-bucket/chunks/doc_test.jsonl"]
    assert [c["chunk_id"] for c in indexed["written"]] == ["c1", "c2"]


def test_queue_worker_completes_waiting_workflow(indexed, monkeypatch):
    class FakeStepFunctions:
        def __init__(self):
            self.success = []
            self.failure = []

        def send_task_success(self, **kwargs):
            self.success.append(kwargs)

        def send_task_failure(self, **kwargs):
            self.failure.append(kwargs)

    client = FakeStepFunctions()
    monkeypatch.setattr(indexer_handler, "_stepfunctions_client", lambda: client)
    message = {**event(), "task_token": "token-test"}

    result = indexer_handler.lambda_handler(
        {"Records": [{"body": json.dumps(message)}]}, None
    )

    assert result == {"batchItemFailures": []}
    assert indexed["paths"] == ["s3://test-bucket/chunks/doc_test.jsonl"]
    assert client.success == [{
        "taskToken": "token-test",
        "output": json.dumps({"document_id": "doc_test", "status": "indexed", "indexed_count": 2}),
    }]
    assert client.failure == []


def test_queue_worker_reports_indexing_failure_to_workflow(indexed, monkeypatch):
    class FakeStepFunctions:
        def __init__(self):
            self.failure = []

        def send_task_success(self, **kwargs):
            raise AssertionError("failed indexing must not report success")

        def send_task_failure(self, **kwargs):
            self.failure.append(kwargs)

    def fail_indexing(chunks):
        raise RuntimeError("Bedrock throttled")

    client = FakeStepFunctions()
    monkeypatch.setattr(indexer_handler, "index_chunks", fail_indexing)
    monkeypatch.setattr(indexer_handler, "_stepfunctions_client", lambda: client)
    message = {**event(), "task_token": "token-test"}

    result = indexer_handler.lambda_handler(
        {"Records": [{"body": json.dumps(message)}]}, None
    )

    assert result == {"batchItemFailures": []}
    assert client.failure == [{
        "taskToken": "token-test",
        "error": "RuntimeError",
        "cause": "Bedrock throttled",
    }]


def test_bucket_defaults_to_configured_bucket(indexed):
    payload = event()
    del payload["bucket"]
    assert indexer_handler.lambda_handler(payload, None)["indexed_count"] == 2


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"bucket": "other-bucket"}, "bucket"),
        ({"chunks_key": ""}, "chunks_key"),
        ({"chunks_key": "raw/doc_test.jsonl"}, "chunks_key"),
        ({"chunks_key": "chunks/"}, "chunks_key"),
        # A bare prefix would make read_chunks index every document under it.
        ({"chunks_key": "chunks/doc"}, "chunks_key"),
        ({"chunks_key": "chunks/../raw/doc_test.jsonl"}, "chunks_key"),
    ],
)
def test_rejects_invalid_input(indexed, overrides, message):
    with pytest.raises(ValueError, match=message):
        indexer_handler.lambda_handler(event(**overrides), None)
    assert indexed["paths"] == []


def test_unknown_game_fails_with_the_model_indexer(monkeypatch, pipeline_env):
    """A game missing from games.json stops the model indexer's index_chunks call."""
    text = json.dumps(chunk("c1", game_id="wingspan"))
    monkeypatch.setattr("arbiter.chunks._s3_texts", lambda uri: [text])
    with pytest.raises(ValueError, match="not in games.json"):
        indexer_handler.lambda_handler(event(), None)
