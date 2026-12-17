"""Checks the handoffs between steps, where a renamed field would break the pipeline.

    API -> ProcessDocument -> IndexChunks -> arbiter.index
"""

import json
import re
from pathlib import Path

from conftest import processor_event
from lambda_handlers import indexer_handler, processor_handler

ROOT = Path(__file__).resolve().parents[2]
STATE_MACHINE_TF = ROOT / "infra" / "modules" / "app" / "data_pipeline.tf"
DOCUMENTS_HANDLER = ROOT / "api" / "gateway" / "src" / "handlers" / "document_ingestion.py"


def _index_chunks_payload_paths():
    """The "<field>.$" = "$.<path>" pairs in the IndexChunks Payload block."""
    tf = STATE_MACHINE_TF.read_text()
    state = tf[tf.index("IndexChunks = {"):tf.index("Succeeded = {")]
    payload = state[state.index("MessageBody = {"):]
    payload = payload[:payload.index("}")]
    return {
        key: value for key, value in re.findall(r'"(\w+)\.\$"\s*=\s*"\$\.(\w+)"', payload)
        if key != "task_token"
    }


def test_indexing_task_queues_with_a_callback_token():
    tf = STATE_MACHINE_TF.read_text()
    state = tf[tf.index("IndexChunks = {"):tf.index("Succeeded = {")]
    assert 'arn:aws:states:::sqs:sendMessage.waitForTaskToken' in state
    assert '"task_token.$"  = "$$.Task.Token"' in state
    assert 'MessageGroupId = "indexing"' in state


def test_index_chunks_reads_fields_the_processor_returns(fake_s3):
    paths = _index_chunks_payload_paths()
    assert set(paths) == {"document_id", "bucket", "chunks_key"}

    processor_output = processor_handler.lambda_handler(processor_event(), None)
    missing = [path for path in paths.values() if path not in processor_output]
    assert not missing, f"IndexChunks reads {missing}, which the processor does not return"


def test_processor_input_matches_what_the_api_sends():
    """The API's start_execution input has the keys the processor reads."""
    source = DOCUMENTS_HANDLER.read_text()
    call = source[source.index("start_execution("):]
    for key in ("document_id", "raw_bucket", "raw_key", "metadata"):
        assert f'"{key}"' in call[:call.index("return response")]


def test_processor_chunks_pass_the_model_indexers_checks_end_to_end(fake_s3, monkeypatch):
    """Processor output passes the model backend's read_chunks and index_chunks checks."""
    processor_output = processor_handler.lambda_handler(processor_event(), None)
    chunk_file = fake_s3.objects[processor_output["chunks_key"]].decode("utf-8")
    monkeypatch.setattr("arbiter.chunks._s3_texts", lambda uri: [chunk_file])

    written = []

    class FakeBedrock:
        def invoke_model(self, **kwargs):
            import io
            return {"body": io.BytesIO(json.dumps({"embedding": [0.0] * 1024}).encode())}

    class FakeVectors:
        def put_vectors(self, **kwargs):
            written.extend(kwargs["vectors"])

    monkeypatch.setattr(
        "arbiter.index._client",
        lambda name: FakeBedrock() if name == "bedrock-runtime" else FakeVectors(),
    )

    payload = {key: processor_output[path] for key, path in _index_chunks_payload_paths().items()}
    result = indexer_handler.lambda_handler(payload, None)

    assert result["indexed_count"] == processor_output["chunk_count"] == len(written)
    first = written[0]
    assert first["metadata"]["game_id"] == "catan"
    assert "robber" in first["metadata"]["text"]
