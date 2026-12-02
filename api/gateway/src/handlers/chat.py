import uuid
from typing import Any

from shared.http import ApiError, error_response, json_body, request_id, response
from shared.validation import validate_chat_request


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = request_id(context)
    try:
        request = validate_chat_request(json_body(event))
        conversation_id = request["conversation_id"] or f"conv_{uuid.uuid4().hex}"
        return response(
            200,
            {
                "request_id": req_id,
                "conversation_id": conversation_id,
                "game_name": request["game_name"],
                "answer": "The rules service is not connected yet.",
                "sources": [],
            },
        )
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception:
        return error_response(
            ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred."), req_id
        )

