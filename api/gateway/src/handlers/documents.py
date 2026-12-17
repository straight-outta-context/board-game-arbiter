import logging
import os
import uuid
from pathlib import PurePath
from typing import Any

from shared.http import ApiError, error_response, json_body, request_id, response

logger = logging.getLogger(__name__)
UPLOAD_URL_TTL_SECONDS = 300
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
        value = json_body(event)
        filename = value.get("filename")
        content_type = value.get("content_type")
        extension = validate_upload_request(filename, content_type)
        document_id = f"doc_{uuid.uuid4().hex}"
        bucket = os.environ["BGA_RAW_BUCKET"]
        raw_prefix = os.environ.get("BGA_RAW_PREFIX", "raw/").strip("/")
        raw_key = f"{raw_prefix}/{document_id}{extension}"
        upload_url = _aws_client("s3").generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": raw_key, "ContentType": content_type},
            ExpiresIn=UPLOAD_URL_TTL_SECONDS,
        )
        return response(
            201,
            {
                "document_id": document_id,
                "status": "awaiting_upload",
                "upload_url": upload_url,
                "upload_headers": {"Content-Type": content_type},
                "expires_in": UPLOAD_URL_TTL_SECONDS,
            },
        )
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception as exc:
        logger.exception("Unhandled error while creating document upload %s", req_id)
        details = None
        if os.environ.get("ARBITER_EXPOSE_ERRORS", "").lower() == "true":
            details = {"type": type(exc).__name__, "message": str(exc)}
        return error_response(
            ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.", details),
            req_id,
        )


def validate_upload_request(filename: Any, content_type: Any) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise ApiError(400, "INVALID_REQUEST", "A filename is required.")
    if not isinstance(content_type, str) or content_type not in SUPPORTED_DOCUMENT_TYPES:
        supported = ", ".join(SUPPORTED_DOCUMENT_TYPES)
        raise ApiError(415, "INVALID_REQUEST", f"The file must use one of: {supported}.")
    extension = PurePath(filename).suffix.lower()
    if extension not in SUPPORTED_DOCUMENT_TYPES[content_type]:
        expected = " or ".join(SUPPORTED_DOCUMENT_TYPES[content_type])
        raise ApiError(
            400,
            "INVALID_REQUEST",
            f"The uploaded filename must end in {expected} for {content_type}.",
        )
    return extension
