import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jsonschema
import yaml

from handlers.chat import lambda_handler as chat_handler
from handlers.documents import lambda_handler as documents_handler
from handlers.document_ingestion import lambda_handler as document_ingestion_handler
from handlers.document_status import lambda_handler as document_status_handler
from handlers.games import lambda_handler as games_handler
from test_handlers import json_event, upload_request


CONTEXT = SimpleNamespace(aws_request_id="req_contract_test")
SCHEMAS_PATH = Path(__file__).parents[2] / "components" / "schemas.yaml"


def load_schemas() -> dict[str, Any]:
    with SCHEMAS_PATH.open(encoding="utf-8") as stream:
        schemas = yaml.safe_load(stream)

    # OpenAPI stores schemas as a named map and uses refs such as #/ChatResponse.
    # Wrap that map as JSON Schema definitions for Draft 4 validation.
    def rewrite_refs(value: Any) -> Any:
        if isinstance(value, dict):
            result = {key: rewrite_refs(child) for key, child in value.items()}
            ref = result.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/"):
                result["$ref"] = "#/definitions/" + ref[2:]
            return result
        if isinstance(value, list):
            return [rewrite_refs(child) for child in value]
        return value

    return rewrite_refs(copy.deepcopy(schemas))


SCHEMAS = load_schemas()


def assert_matches(schema_name: str, value: Any) -> None:
    contract = {
        "$schema": "http://json-schema.org/draft-04/schema#",
        "$ref": f"#/definitions/{schema_name}",
        "definitions": SCHEMAS,
    }
    jsonschema.Draft4Validator.check_schema(contract)
    jsonschema.validate(value, contract, cls=jsonschema.Draft4Validator)


def body(result: dict[str, Any]) -> Any:
    return json.loads(result["body"])


def test_chat_request_and_response_match_openapi_types(monkeypatch):
    monkeypatch.setattr(
        "handlers.chat.answer_question",
        lambda game_name, query, use_retrieval: {
            "game_name": game_name,
            "answer": "No ruling found.",
            "sources": [],
        },
    )
    request = {
        "game_name": "Catan",
        "query": "Can I build here?",
        "use_retrieval": True,
    }
    assert_matches("ChatRequest", request)
    result = chat_handler(
        {"headers": {"content-type": "application/json"}, "body": json.dumps(request)},
        CONTEXT,
    )
    assert result["statusCode"] == 200
    assert_matches("ChatResponse", body(result))


def test_games_response_matches_openapi_types():
    result = games_handler({}, CONTEXT)
    assert result["statusCode"] == 200
    assert_matches("GamesResponse", body(result))


def test_document_upload_and_ingestion_match_openapi_types(monkeypatch):
    class Client:
        def generate_presigned_url(self, operation, **kwargs):
            return "https://uploads.example/rules"

    monkeypatch.setenv("BGA_RAW_BUCKET", "test-bucket")
    monkeypatch.setattr("handlers.documents._aws_client", lambda service: Client())
    upload = upload_request()
    assert_matches("CreateDocumentUploadRequest", upload)
    result = documents_handler(json_event(upload), CONTEXT)
    assert result["statusCode"] == 201
    assert_matches("CreateDocumentUploadResponse", body(result))

    class S3Client:
        def head_object(self, **kwargs):
            return {"ContentLength": 100, "ContentType": "application/pdf"}

    class StepFunctionsClient:
        def start_execution(self, **kwargs):
            pass

    monkeypatch.setenv("BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test")
    monkeypatch.setattr(
        "handlers.document_ingestion._aws_client",
        lambda service: S3Client() if service == "s3" else StepFunctionsClient(),
    )
    metadata = {
        "game_name": "Catan",
        "authority": "official",
        "source_title": "CATAN Base Game Rules",
        "player_count": {"min": 3, "max": 4},
    }
    assert_matches("DocumentMetadata", metadata)
    ingestion = {"metadata": metadata, **upload}
    assert_matches("StartDocumentIngestionRequest", ingestion)
    result = document_ingestion_handler(
        json_event(ingestion, document_id=body(result)["document_id"]), CONTEXT
    )
    assert result["statusCode"] == 202
    assert_matches("StartDocumentIngestionResponse", body(result))


def test_error_response_matches_openapi_types():
    result = chat_handler(
        {
            "headers": {"content-type": "application/json"},
            "body": json.dumps({"game_name": "Catan"}),
        },
        CONTEXT,
    )
    assert result["statusCode"] == 400
    assert_matches("ErrorResponse", body(result))


def test_document_status_response_matches_openapi_types(monkeypatch):
    class Client:
        def describe_execution(self, **kwargs):
            return {"status": "SUCCEEDED"}

    monkeypatch.setenv(
        "BGA_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123:stateMachine:test"
    )
    monkeypatch.setattr("handlers.document_status._aws_client", lambda service: Client())
    result = document_status_handler(
        {"pathParameters": {"document_id": "doc_" + "c" * 32}}, CONTEXT
    )
    assert result["statusCode"] == 200
    assert_matches("DocumentStatusResponse", body(result))

