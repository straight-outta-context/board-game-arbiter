import json
import logging
import os
import re
from typing import Any

from handlers.documents import validate_upload_request
from shared.http import ApiError, error_response, json_body, request_id, response
from shared.validation import validate_metadata

logger = logging.getLogger(__name__)
DOCUMENT_ID_PATTERN = re.compile(r"^doc_[0-9a-f]{32}$")


def _aws_client(service_name: str) -> Any:
    import boto3

    return boto3.client(service_name)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = request_id(context)
    try:
        document_id = str((event.get("pathParameters") or {}).get("document_id", ""))
        if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
            raise ApiError(400, "INVALID_REQUEST", "A valid document_id is required.")
        value = json_body(event)
        metadata = validate_metadata(value.get("metadata"))
        extension = validate_upload_request(value.get("filename"), value.get("content_type"))
        bucket = os.environ["BGA_RAW_BUCKET"]
        raw_prefix = os.environ.get("BGA_RAW_PREFIX", "raw/").strip("/")
        raw_key = f"{raw_prefix}/{document_id}{extension}"
        try:
            uploaded = _aws_client("s3").head_object(Bucket=bucket, Key=raw_key)
        except Exception as exc:
            if _aws_error_code(exc) in {"404", "NoSuchKey", "NotFound"}:
                raise ApiError(
                    404, "DOCUMENT_NOT_FOUND", "Upload the document before starting processing."
                ) from exc
            raise
        if uploaded.get("ContentLength", 0) <= 0:
            raise ApiError(400, "INVALID_REQUEST", "The uploaded file must not be empty.")
        if str(uploaded.get("ContentType", "")).lower() != value["content_type"]:
            raise ApiError(400, "INVALID_REQUEST", "The uploaded file type does not match the request.")

        pipeline_metadata = {
            **metadata,
            "game_id": metadata.get("game_id") or _slug(metadata["game_name"]),
            "source_id": metadata.get("source_id") or document_id,
        }
        _aws_client("stepfunctions").start_execution(
            stateMachineArn=os.environ["BGA_STATE_MACHINE_ARN"],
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
        return response(202, {"document_id": document_id, "status": "processing"})
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception as exc:
        logger.exception("Unhandled error while starting document ingestion %s", req_id)
        details = None
        if os.environ.get("ARBITER_EXPOSE_ERRORS", "").lower() == "true":
            details = {"type": type(exc).__name__, "message": str(exc)}
        return error_response(
            ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.", details),
            req_id,
        )


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "game"


def _aws_error_code(exc: Exception) -> str | None:
    response_value = getattr(exc, "response", None)
    if not isinstance(response_value, dict):
        return None
    error = response_value.get("Error")
    return error.get("Code") if isinstance(error, dict) else None
