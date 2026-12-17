from typing import Any
from urllib.parse import urlparse

from shared.http import ApiError


AUTHORITY_VALUES = {"official", "unofficial"}
SOURCE_TYPE_VALUES = {
    "official_rulebook",
    "official_faq",
    "official_errata",
    "official_supplement",
    "unofficial_rulebook",
    "unofficial_faq",
    "community_discussion",
    "wiki",
    "other",
}


def reject_unknown_fields(value: dict[str, Any], allowed: set[str], location: str) -> None:
    unknown = sorted(value.keys() - allowed)
    if unknown:
        raise ApiError(
            400,
            "INVALID_REQUEST",
            f"Unknown {location} field(s): {', '.join(unknown)}.",
            {"fields": unknown},
        )


def required_string(value: dict[str, Any], field: str) -> str:
    result = value.get(field)
    if not isinstance(result, str) or not result.strip():
        raise ApiError(400, "INVALID_REQUEST", f"The {field} field is required.")
    return result.strip()


def optional_string(value: dict[str, Any], field: str) -> str | None:
    result = value.get(field)
    if result is None:
        return None
    if not isinstance(result, str) or not result.strip():
        raise ApiError(
            400, "INVALID_REQUEST", f"The {field} field must be a non-empty string."
        )
    return result.strip()


def validate_chat_request(value: dict[str, Any]) -> dict[str, Any]:
    reject_unknown_fields(
        value,
        {"game_name", "query", "conversation_id", "use_retrieval"},
        "request",
    )
    conversation_id = optional_string(value, "conversation_id")
    use_retrieval = value.get("use_retrieval", True)
    if not isinstance(use_retrieval, bool):
        raise ApiError(
            400, "INVALID_REQUEST", "The use_retrieval field must be a boolean."
        )
    return {
        "game_name": required_string(value, "game_name"),
        "query": required_string(value, "query"),
        "conversation_id": conversation_id,
        "use_retrieval": use_retrieval,
    }


def validate_metadata(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ApiError(400, "INVALID_REQUEST", "The metadata part must be a JSON object.")
    allowed = {
        "game_name",
        "edition_id",
        "expansion_id",
        "player_count",
        "language",
        "source_name",
        "source_type",
        "authority",
        "source_title",
        "source_url",
        "source_version",
    }
    reject_unknown_fields(value, allowed, "metadata")
    cleaned = {
        "game_name": required_string(value, "game_name"),
        "authority": required_string(value, "authority"),
        "source_title": required_string(value, "source_title"),
    }
    if cleaned["authority"] not in AUTHORITY_VALUES:
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "The authority field must be official or unofficial.",
        )
    for field in allowed - {"game_name", "authority", "source_title", "player_count"}:
        item = optional_string(value, field)
        if item is not None:
            cleaned[field] = item
    if "source_type" in cleaned and cleaned["source_type"] not in SOURCE_TYPE_VALUES:
        raise ApiError(400, "INVALID_REQUEST", "The source_type field is invalid.")
    if "source_url" in cleaned:
        url = urlparse(cleaned["source_url"])
        if url.scheme not in {"http", "https"} or not url.netloc:
            raise ApiError(400, "INVALID_REQUEST", "The source_url field must be a URL.")
    if "player_count" in value and value["player_count"] is not None:
        cleaned["player_count"] = validate_player_count(value["player_count"])
    return cleaned


def validate_player_count(value: Any) -> dict[str, int]:
    if not isinstance(value, dict) or not value:
        raise ApiError(
            400, "INVALID_REQUEST", "The player_count field must contain min or max."
        )
    reject_unknown_fields(value, {"min", "max"}, "player_count")
    for field, count in value.items():
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ApiError(
                400,
                "INVALID_REQUEST",
                f"player_count.{field} must be a positive integer.",
            )
    if "min" in value and "max" in value and value["min"] > value["max"]:
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "player_count.min cannot be greater than player_count.max.",
        )
    return value

