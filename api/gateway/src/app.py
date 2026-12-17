from typing import Any, Callable

from handlers.chat import lambda_handler as chat_handler
from handlers.documents import lambda_handler as documents_handler
from handlers.document_ingestion import lambda_handler as document_ingestion_handler
from handlers.document_status import lambda_handler as document_status_handler
from handlers.games import lambda_handler as games_handler
from shared.http import ApiError, error_response, request_id


Handler = Callable[[dict[str, Any], Any], dict[str, Any]]
ROUTES: dict[str, Handler] = {
    "POST /v1/chat": chat_handler,
    "GET /v1/games": games_handler,
    "POST /v1/documents": documents_handler,
    "POST /v1/documents/{document_id}/ingestion": document_ingestion_handler,
    "GET /v1/documents/{document_id}": document_status_handler,
}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Optional single-Lambda router; endpoints may also use their handlers directly."""
    route_key = event.get("routeKey")
    handler = ROUTES.get(route_key)
    if handler is None:
        return error_response(
            ApiError(404, "INVALID_REQUEST", "The requested route does not exist."),
            request_id(context),
        )
    return handler(event, context)

