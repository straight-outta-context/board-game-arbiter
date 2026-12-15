import json
import logging
import os
import re
import uuid
from email.parser import BytesParser
from email.policy import default
from typing import Any

from shared.http import ApiError, body_bytes, error_response, header, request_id, response
from shared.validation import validate_metadata


logger = logging.getLogger(__name__)

SUPPORTED_DOCUMENT_TYPES = {
    "application/pdf": (".pdf",),
    "text/plain": (".txt",),
    "text/html": (".html", ".htm"),
}


def _aws_client(service_name: str) -> Any:
    import boto3

    return boto3.client(service_name)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = request_id(context)
    try:
        metadata, filename, content_type, document = parse_upload(event)
        metadata = validate_metadata(metadata)
        extension = validate_document(filename, content_type, document)
        document_id = f"doc_{uuid.uuid4().hex}"
        bucket = os.environ["BGA_RAW_BUCKET"]
        state_machine_arn = os.environ["BGA_STATE_MACHINE_ARN"]
        raw_prefix = os.environ.get("BGA_RAW_PREFIX", "raw/").strip("/")
        raw_key = f"{raw_prefix}/{document_id}{extension}"

        # The indexer rejects any game_id not in model/arbiter/games.json, and this
        # slug only matches it for simple names. See https://github.com/straight-outta-context/board-game-arbiter/issues/14.
        pipeline_metadata = {
            **metadata,
            "game_id": metadata.get("game_id") or _slug(metadata["game_name"]),
            "source_id": metadata.get("source_id") or document_id,
        }
        _aws_client("s3").put_object(
            Bucket=bucket,
            Key=raw_key,
            Body=document,
            ContentType=content_type,
        )
        _aws_client("stepfunctions").start_execution(
            stateMachineArn=state_machine_arn,
            name=document_id,
            input=json.dumps(
                {
                    "document_id": document_id,
                    "raw_bucket": bucket,
                    "raw_key": raw_key,
                    "metadata": pipeline_metadata,
                }
            ),
        )
        return response(
            202,
            {"document_id": document_id, "status": "processing"},
        )

    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception as exc:
        logger.exception("Unhandled error while uploading document request %s", req_id)
        details = None
        if os.environ.get("ARBITER_EXPOSE_ERRORS", "").lower() == "true":
            details = {"type": type(exc).__name__, "message": str(exc)}
        return error_response(
            ApiError(
                500,
                "INTERNAL_ERROR",
                "An unexpected error occurred.",
                details,
            ),
            req_id,
        )


def parse_upload(event: dict[str, Any]) -> tuple[Any, str, str, bytes]:
    content_type = header(event, "content-type") or ""
    if not content_type.lower().startswith("multipart/form-data;"):
        raise ApiError(
            415, "INVALID_REQUEST", "Content-Type must be multipart/form-data."
        )
    raw = body_bytes(event)
    if not raw:
        raise ApiError(400, "INVALID_REQUEST", "A multipart request body is required.")
    message = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + raw
    )
    if not message.is_multipart():
        raise ApiError(400, "INVALID_REQUEST", "The multipart request is invalid.")
    parts: dict[str, Any] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name not in {"metadata", "file"}:
            raise ApiError(400, "INVALID_REQUEST", f"Unknown multipart field: {name}.")
        if name in parts:
            raise ApiError(400, "INVALID_REQUEST", f"The {name} part was provided twice.")
        parts[name] = part
    if "metadata" not in parts or "file" not in parts:
        raise ApiError(
            400, "INVALID_REQUEST", "Both metadata and file parts are required."
        )
    metadata_part = parts["metadata"]
    if metadata_part.get_content_type() != "application/json":
        raise ApiError(
            415, "INVALID_REQUEST", "The metadata part must use application/json."
        )
    try:
        metadata = json.loads(metadata_part.get_payload(decode=True))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise ApiError(400, "INVALID_REQUEST", "The metadata part is not valid JSON.") from exc
    file_part = parts["file"]
    file_content_type = file_part.get_content_type().lower()
    if file_content_type not in SUPPORTED_DOCUMENT_TYPES:
        supported = ", ".join(SUPPORTED_DOCUMENT_TYPES)
        raise ApiError(
            415,
            "INVALID_REQUEST",
            f"The file part must use one of: {supported}.",
        )
    filename = file_part.get_filename() or ""
    return metadata, filename, file_content_type, file_part.get_payload(decode=True) or b""


def validate_document(filename: str, content_type: str, value: bytes) -> str:
    filename_lower = filename.lower()
    extensions = SUPPORTED_DOCUMENT_TYPES[content_type]
    extension = next((item for item in extensions if filename_lower.endswith(item)), None)
    if extension is None:
        expected = " or ".join(extensions)
        raise ApiError(
            400,
            "INVALID_REQUEST",
            f"The uploaded filename must end in {expected} for {content_type}.",
        )
    if not value:
        raise ApiError(400, "INVALID_REQUEST", "The uploaded file must not be empty.")
    if content_type == "application/pdf" and not value.startswith(b"%PDF-"):
        raise ApiError(400, "INVALID_REQUEST", "The uploaded file is not a valid PDF.")
    return extension


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "game"

