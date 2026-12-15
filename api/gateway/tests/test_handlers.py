import base64
import json
from types import SimpleNamespace

import pytest

from app import lambda_handler as gateway_handler
from handlers.chat import lambda_handler as chat_handler
from handlers.documents import lambda_handler as documents_handler
from handlers.document_status import lambda_handler as document_status_handler
from handlers.games import lambda_handler as games_handler


CONTEXT = SimpleNamespace(aws_request_id="req_test")


def decoded(result):
    return json.loads(result["body"])


def multipart(
    metadata,
    file_value=b"%PDF-1.7\ncontent",
    filename="rules.pdf",
    file_content_type="application/pdf",
):
    boundary = "test-boundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="metadata"\r\n'
        "Content-Type: application/json\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {file_content_type}\r\n\r\n"
    ).encode() + file_value + f"\r\n--{boundary}--\r\n".encode()
    return {
        "headers": {"content-type": f"multipart/form-data; boundary={boundary}"},
        "body": base64.b64encode(body).decode(),
        "isBase64Encoded": True,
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


def test_document_accepts_valid_metadata_and_pdf(monkeypatch):
    calls = {}

    class Client:
        def __init__(self, service):
            self.service = service

        def put_object(self, **kwargs):
            calls["put_object"] = kwargs

        def start_execution(self, **kwargs):
            calls["start_execution"] = kwargs

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setenv("BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test")
    monkeypatch.setattr("handlers.documents._aws_client", Client)
    event = multipart(
        {"game_name": "Catan", "authority": "official", "source_title": "Rules"}
    )
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 202
    assert decoded(result)["status"] == "processing"
    document_id = decoded(result)["document_id"]
    assert calls["put_object"]["Key"] == f"raw/{document_id}.pdf"
    execution = calls["start_execution"]
    assert execution["name"] == document_id
    assert json.loads(execution["input"]) == {
        "document_id": document_id,
        "raw_bucket": "test-bucket",
        "raw_key": f"raw/{document_id}.pdf",
        "metadata": {
            "game_name": "Catan",
            "authority": "official",
            "source_title": "Rules",
            "game_id": "catan",
            "source_id": document_id,
        },
    }


@pytest.mark.parametrize(
    "filename,content_type,file_value,extension",
    [
        ("rules.txt", "text/plain", b"Players take turns.", ".txt"),
        ("rules.html", "text/html", b"<html><body><p>Players take turns.</p></body></html>", ".html"),
        ("rules.htm", "text/html", b"<p>Players take turns.</p>", ".htm"),
    ],
)
def test_document_accepts_text_and_html(
    monkeypatch, filename, content_type, file_value, extension
):
    calls = {}

    class Client:
        def __init__(self, service):
            self.service = service

        def put_object(self, **kwargs):
            calls["put_object"] = kwargs

        def start_execution(self, **kwargs):
            calls["start_execution"] = kwargs

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setenv("BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test")
    monkeypatch.setattr("handlers.documents._aws_client", Client)

    result = documents_handler(
        multipart(
            {"game_name": "Catan", "authority": "official", "source_title": "Rules"},
            file_value=file_value,
            filename=filename,
            file_content_type=content_type,
        ),
        CONTEXT,
    )

    assert result["statusCode"] == 202
    document_id = decoded(result)["document_id"]
    assert calls["put_object"]["Key"] == f"raw/{document_id}{extension}"
    assert calls["put_object"]["ContentType"] == content_type
    execution_input = json.loads(calls["start_execution"]["input"])
    assert execution_input["raw_key"] == f"raw/{document_id}{extension}"


def test_document_exposes_unhandled_error_details_only_when_enabled(monkeypatch):
    monkeypatch.setenv("ARBITER_EXPOSE_ERRORS", "true")
    monkeypatch.setattr(
        "handlers.documents.validate_metadata",
        lambda *_: (_ for _ in ()).throw(RuntimeError("storage unavailable")),
    )
    result = documents_handler(
        multipart(
            {"game_name": "Catan", "authority": "official", "source_title": "Rules"}
        ),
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
        "handlers.documents.validate_metadata",
        lambda *_: (_ for _ in ()).throw(RuntimeError("storage unavailable")),
    )
    result = documents_handler(
        multipart(
            {"game_name": "Catan", "authority": "official", "source_title": "Rules"}
        ),
        CONTEXT,
    )
    assert result["statusCode"] == 500
    assert decoded(result)["error"]["details"] is None


def test_document_rejects_non_pdf_content():
    event = multipart(
        {"game_name": "Catan", "authority": "official", "source_title": "Rules"},
        file_value=b"not a pdf",
    )
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 400


def test_document_rejects_unsupported_file_type():
    event = multipart(
        {"game_name": "Catan", "authority": "official", "source_title": "Rules"},
        file_value=b"name,value\nplayers,4",
        filename="rules.csv",
        file_content_type="text/csv",
    )
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 415


def test_document_rejects_mismatched_extension_and_content_type():
    event = multipart(
        {"game_name": "Catan", "authority": "official", "source_title": "Rules"},
        file_value=b"Players take turns.",
        filename="rules.html",
        file_content_type="text/plain",
    )
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 400


def test_document_rejects_inverted_player_count():
    event = multipart(
        {
            "game_name": "Catan",
            "authority": "official",
            "source_title": "Rules",
            "player_count": {"min": 5, "max": 2},
        }
    )
    result = documents_handler(event, CONTEXT)
    assert result["statusCode"] == 400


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
