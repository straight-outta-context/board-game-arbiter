import base64
import json
import uuid
from typing import Any


JSON_HEADERS = {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
}


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def request_id(context: Any) -> str:
    aws_request_id = getattr(context, "aws_request_id", None)
    return aws_request_id or f"req_{uuid.uuid4().hex}"


def response(status_code: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": JSON_HEADERS,
        "body": json.dumps(body, separators=(",", ":")),
        "isBase64Encoded": False,
    }


def error_response(error: ApiError, req_id: str) -> dict[str, Any]:
    return response(
        error.status_code,
        {
            "error": {
                "code": error.code,
                "message": error.message,
                "details": error.details,
            },
            "request_id": req_id,
        },
    )


def header(event: dict[str, Any], name: str) -> str | None:
    expected = name.lower()
    for key, value in (event.get("headers") or {}).items():
        if key.lower() == expected:
            return value
    return None


def body_bytes(event: dict[str, Any]) -> bytes:
    body = event.get("body")
    if body is None:
        return b""
    if not isinstance(body, str):
        raise ApiError(400, "INVALID_REQUEST", "The request body is invalid.")
    if event.get("isBase64Encoded"):
        try:
            return base64.b64decode(body, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ApiError(
                400, "INVALID_REQUEST", "The request body is not valid base64."
            ) from exc
    return body.encode("utf-8")


def json_body(event: dict[str, Any]) -> dict[str, Any]:
    content_type = header(event, "content-type") or ""
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise ApiError(
            415, "INVALID_REQUEST", "Content-Type must be application/json."
        )
    raw = body_bytes(event)
    if not raw:
        raise ApiError(400, "INVALID_REQUEST", "A JSON request body is required.")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError(400, "INVALID_REQUEST", "The request body is not valid JSON.") from exc
    if not isinstance(value, dict):
        raise ApiError(400, "INVALID_REQUEST", "The request body must be a JSON object.")
    return value

