import json
from types import SimpleNamespace

import pytest

from app import lambda_handler as gateway_handler
from handlers.chat import lambda_handler as chat_handler
from handlers.documents import lambda_handler as documents_handler
from handlers.document_ingestion import lambda_handler as document_ingestion_handler
from handlers.document_status import lambda_handler as document_status_handler
from handlers.games import lambda_handler as games_handler


CONTEXT = SimpleNamespace(aws_request_id="req_test")


def decoded(result):
    return json.loads(result["body"])


def json_event(value, *, document_id=None):
    event = {
        "headers": {"content-type": "application/json"},
        "body": json.dumps(value),
    }
    if document_id:
        event["pathParameters"] = {"document_id": document_id}
    return event


def upload_request(filename="rules.pdf", content_type="application/pdf"):
    return {
        "filename": filename,
        "content_type": content_type,
    }


def test_chat_accepts_valid_request_and_empty_sources(monkeypatch):
    monkeypatch.setattr(
        "handlers.chat.answer_question",
        lambda game_name, query, use_retrieval: {
            "game_name": game_name,
            "answer": "No ruling found.",
            "sources": [],
        },
    )
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps({"game_name": "Catan", "query": "Can I build?"}),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 200
    assert decoded(result)["sources"] == []


def test_chat_passes_use_retrieval_to_model(monkeypatch):
    calls = []

    def fake_answer(game_name, query, use_retrieval):
        calls.append(use_retrieval)
        return {"game_name": game_name, "answer": "No.", "sources": []}

    monkeypatch.setattr("handlers.chat.answer_question", fake_answer)
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps(
                {"game_name": "Catan", "query": "Can I build?", "use_retrieval": False}
            ),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 200
    assert calls == [False]


def test_chat_rejects_non_boolean_use_retrieval():
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps(
                {"game_name": "Catan", "query": "Can I build?", "use_retrieval": "false"}
            ),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 400


def test_chat_rejects_missing_query():
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps({"game_name": "Catan"}),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 400
    assert decoded(result)["error"]["code"] == "INVALID_REQUEST"


def test_chat_exposes_unhandled_error_details_only_when_enabled(monkeypatch):
    monkeypatch.setenv("ARBITER_EXPOSE_ERRORS", "true")
    monkeypatch.setattr(
        "handlers.chat.answer_question",
            lambda *_, **__: (_ for _ in ()).throw(RuntimeError("model unavailable")),
    )
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps({"game_name": "Catan", "query": "Can I build?"}),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 500
    assert decoded(result)["error"]["details"] == {
        "type": "RuntimeError",
        "message": "model unavailable",
    }


def test_games_returns_model_game_list():
    result = games_handler({}, CONTEXT)
    assert result["statusCode"] == 200
    assert decoded(result) == {"games": ["Catan", "Ticket to Ride: Europe", "Warhammer"]}


def test_document_creates_presigned_upload_in_existing_raw_prefix(monkeypatch):
    calls = {}

    class Client:
        def generate_presigned_url(self, operation, **kwargs):
            calls.update(operation=operation, **kwargs)
            return "https://uploads.example/rules"

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setattr("handlers.documents._aws_client", lambda service: Client())
    result = documents_handler(json_event(upload_request()), CONTEXT)
    payload = decoded(result)

    assert result["statusCode"] == 201
    assert payload["status"] == "awaiting_upload"
    assert payload["upload_url"] == "https://uploads.example/rules"
    assert payload["upload_headers"] == {"Content-Type": "application/pdf"}
    assert calls["operation"] == "put_object"
    assert calls["Params"] == {
        "Bucket": "test-bucket",
        "Key": f"raw/{payload['document_id']}.pdf",
        "ContentType": "application/pdf",
    }


@pytest.mark.parametrize(
    "filename,content_type,file_value,extension",
    [
        ("rules.txt", "text/plain", b"Players take turns.", ".txt"),
        ("rules.html", "text/html", b"<html><body><p>Players take turns.</p></body></html>", ".html"),
        ("rules.htm", "text/html", b"<p>Players take turns.</p>", ".htm"),
    ],
)
def test_document_accepts_text_and_html(monkeypatch, filename, content_type, file_value, extension):
    class Client:
        def generate_presigned_url(self, operation, **kwargs):
            return "https://uploads.example/document"

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setattr("handlers.documents._aws_client", lambda service: Client())
    result = documents_handler(json_event(upload_request(filename, content_type)), CONTEXT)
    assert result["statusCode"] == 201


def test_document_exposes_unhandled_error_details_only_when_enabled(monkeypatch):
    monkeypatch.setenv("ARBITER_EXPOSE_ERRORS", "true")
    monkeypatch.setattr(
        "handlers.documents.validate_upload_request",
        lambda *_: (_ for _ in ()).throw(RuntimeError("storage unavailable")),
    )
    result = documents_handler(
        json_event(upload_request()),
        CONTEXT,
    )
    assert result["statusCode"] == 500
    assert decoded(result)["error"]["details"] == {
        "type": "RuntimeError",
        "message": "storage unavailable",
    }


def test_document_hides_unhandled_error_details_by_default(monkeypatch):
    monkeypatch.delenv("ARBITER_EXPOSE_ERRORS", raising=False)
    monkeypatch.setattr(
        "handlers.documents.validate_upload_request",
        lambda *_: (_ for _ in ()).throw(RuntimeError("storage unavailable")),
    )
    result = documents_handler(
        json_event(upload_request()),
        CONTEXT,
    )
    assert result["statusCode"] == 500
    assert decoded(result)["error"]["details"] is None


def test_document_rejects_unsupported_file_type():
    event = json_event(upload_request("rules.csv", "text/csv"))
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 415


def test_document_rejects_mismatched_extension_and_content_type():
    event = json_event(upload_request("rules.html", "text/plain"))
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 400


def test_document_rejects_inverted_player_count():
    document_id = "doc_" + "a" * 32
    event = json_event(
        {
            "metadata": {
                "game_name": "Catan",
                "authority": "official",
                "source_title": "Rules",
                "player_count": {"min": 5, "max": 2},
            },
            **upload_request(),
        },
        document_id=document_id,
    )
    result = document_ingestion_handler(event, CONTEXT)
    assert result["statusCode"] == 400


def test_document_ingestion_starts_existing_pipeline(monkeypatch):
    calls = {}
    document_id = "doc_" + "a" * 32

    class S3Client:
        def head_object(self, **kwargs):
            calls["head_object"] = kwargs
            return {"ContentLength": 100, "ContentType": "application/pdf"}

    class StepFunctionsClient:
        def start_execution(self, **kwargs):
            calls["start_execution"] = kwargs

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setenv("BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test")
    monkeypatch.setattr(
        "handlers.document_ingestion._aws_client",
        lambda service: S3Client() if service == "s3" else StepFunctionsClient(),
    )
    event = json_event(
        {
            "metadata": {"game_name": "Catan", "authority": "official", "source_title": "Rules"},
            **upload_request(),
        },
        document_id=document_id,
    )
    result = document_ingestion_handler(event, CONTEXT)

    assert result["statusCode"] == 202
    assert calls["head_object"] == {"Bucket": "test-bucket", "Key": f"raw/{document_id}.pdf"}
    execution = calls["start_execution"]
    assert execution["name"] == document_id
    assert json.loads(execution["input"])["raw_key"] == f"raw/{document_id}.pdf"


@pytest.mark.parametrize(
    "workflow_status,finished",
    [("RUNNING", False), ("SUCCEEDED", True), ("FAILED", True)],
)
def test_document_status_reports_whether_processing_finished(
    monkeypatch, workflow_status, finished
):
    document_id = "doc_" + "a" * 32
    calls = {}

    class Client:
        def describe_execution(self, **kwargs):
            calls.update(kwargs)
            return {"status": workflow_status}

    monkeypatch.setenv(
        "BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test"
    )
    monkeypatch.setattr("handlers.document_status._aws_client", lambda service: Client())
    result = document_status_handler(
        {"pathParameters": {"document_id": document_id}}, CONTEXT
    )

    assert result["statusCode"] == 200
    assert decoded(result) == {
        "document_id": document_id,
        "status": workflow_status.lower(),
        "finished": finished,
    }
    assert calls["executionArn"] == (
        f"arn:aws:states:us-east-1:123:execution:test:{document_id}"
    )


def test_document_status_rejects_invalid_document_id():
    result = document_status_handler(
        {"pathParameters": {"document_id": "not-a-document"}}, CONTEXT
    )
    assert result["statusCode"] == 400


def test_document_status_returns_not_found_for_unknown_document(monkeypatch):
    class ExecutionDoesNotExist(Exception):
        response = {"Error": {"Code": "ExecutionDoesNotExist"}}

    class Client:
        def describe_execution(self, **kwargs):
            raise ExecutionDoesNotExist()

    monkeypatch.setenv(
        "BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test"
    )
    monkeypatch.setattr("handlers.document_status._aws_client", lambda service: Client())
    result = document_status_handler(
        {"pathParameters": {"document_id": "doc_" + "d" * 32}}, CONTEXT
    )
    assert result["statusCode"] == 404
    assert decoded(result)["error"]["code"] == "DOCUMENT_NOT_FOUND"


def test_gateway_routes_http_api_event():
    result = gateway_handler(
        {"routeKey": "GET /v1/games", "body": None}, CONTEXT
    )
    assert result["statusCode"] == 200


def test_gateway_routes_document_status(monkeypatch):
    document_id = "doc_" + "b" * 32

    class Client:
        def describe_execution(self, **kwargs):
            return {"status": "RUNNING"}

    monkeypatch.setenv(
        "BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test"
    )
    monkeypatch.setattr("handlers.document_status._aws_client", lambda service: Client())
    result = gateway_handler(
        {
            "routeKey": "GET /v1/documents/{document_id}",
            "pathParameters": {"document_id": document_id},
        },
        CONTEXT,
    )
    assert result["statusCode"] == 200


def test_gateway_rejects_unknown_route():
    result = gateway_handler({"routeKey": "DELETE /v1/games"}, CONTEXT)
    assert result["statusCode"] == 404
