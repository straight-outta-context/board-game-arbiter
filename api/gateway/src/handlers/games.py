from typing import Any

from arbiter.answer import list_games
from shared.http import ApiError, error_response, request_id, response


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req_id = request_id(context)
    try:
        if event.get("body") not in (None, ""):
            raise ApiError(400, "INVALID_REQUEST", "This endpoint does not accept a body.")
        if event.get("queryStringParameters"):
            raise ApiError(
                400, "INVALID_REQUEST", "This endpoint does not accept query parameters."
            )
        return response(200, {"games": list_games()})
    except ApiError as exc:
        return error_response(exc, req_id)
    except Exception:
        return error_response(
            ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred."), req_id
        )

