import logging
import os
import uuid
from typing import Any

from arbiter.answer import answer_question
from shared.http import ApiError, error_response, json_body, request_id, response
from shared.validation import validate_chat_request


logger = logging.getLogger(__name__)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = request_id(context)
    try:
        request = validate_chat_request(json_body(event))
        conversation_id = request["conversation_id"] or f"conv_{uuid.uuid4().hex}"
        result = answer_question(
            request["game_name"],
            request["query"],
            use_retrieval=request["use_retrieval"],
        )
        sources = [
            {key: value for key, value in source.items() if value is not None}
            for source in result["sources"]
        ]
        return response(
            200,
            {
                "request_id": req_id,
                "conversation_id": conversation_id,
                "game_name": result["game_name"],
                "answer": result["answer"],
                "sources": sources,
            },
        )
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception as exc:
        logger.exception("Unhandled error while answering chat request %s", req_id)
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

