"""Thin Lambda handler for POST /v1/chat and GET /v1/games.

All answer logic lives in answer.py. The API Gateway Lambda can use this
handler directly or import answer_question into its own handler.
"""

import json
import uuid

from .answer import answer_question, list_games


def _reply(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def handler(event, context=None):
    path = event.get("rawPath") or event.get("path") or ""

    if path.endswith("/v1/games"):
        return _reply(200, {"games": list_games()})

    if path.endswith("/v1/chat"):
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _reply(400, {"error": "Request body is not valid JSON."})
        game_name, query = body.get("game_name"), body.get("query")
        if not game_name or not query:
            return _reply(400, {"error": "game_name and query are required."})

        result = answer_question(game_name, query)
        return _reply(200, {
            "request_id": getattr(context, "aws_request_id", None) or f"req_{uuid.uuid4().hex}",
            # v1 keeps no memory: the ID is passed through, or a new one is made.
            "conversation_id": body.get("conversation_id") or f"conv_{uuid.uuid4().hex}",
            **result,
        })

    return _reply(404, {"error": f"No route for {path}"})
