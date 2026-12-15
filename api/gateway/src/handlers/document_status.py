import logging
import os
import re
from typing import Any

from shared.http import ApiError, error_response, request_id, response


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

        state_machine_arn = os.environ["BGA_STATE_MACHINE_ARN"]
        execution_arn = _execution_arn(state_machine_arn, document_id)
        try:
            execution = _aws_client("stepfunctions").describe_execution(
                executionArn=execution_arn
            )
        except Exception as exc:
            if _aws_error_code(exc) == "ExecutionDoesNotExist":
                raise ApiError(
                    404, "DOCUMENT_NOT_FOUND", "The requested document was not found."
                ) from exc
            raise

        workflow_status = str(execution["status"]).lower()
        return response(
            200,
            {
                "document_id": document_id,
                "status": workflow_status,
                "finished": workflow_status != "running",
            },
        )
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception as exc:
        logger.exception("Unhandled error while checking document status %s", req_id)
        details = None
        if os.environ.get("ARBITER_EXPOSE_ERRORS", "").lower() == "true":
            details = {"type": type(exc).__name__, "message": str(exc)}
        return error_response(
            ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.", details),
            req_id,
        )


def _execution_arn(state_machine_arn: str, document_id: str) -> str:
    prefix, separator, name = state_machine_arn.rpartition(":stateMachine:")
    if not separator or not prefix or not name:
        raise ValueError("BGA_STATE_MACHINE_ARN is invalid.")
    return f"{prefix}:execution:{name}:{document_id}"


def _aws_error_code(exc: Exception) -> str | None:
    response_value = getattr(exc, "response", None)
    if not isinstance(response_value, dict):
        return None
    error = response_value.get("Error")
    return error.get("Code") if isinstance(error, dict) else None
