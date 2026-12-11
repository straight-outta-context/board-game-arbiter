"""Load and validate the editable JSON source manifest."""

import json
from pathlib import Path
from urllib.parse import urlparse

from .models import PipelineConfig, PlayerCount, Source


def load_manifest(path: Path) -> tuple[PipelineConfig, list[Source]]:
    """Read a manifest and resolve local source paths relative to that file."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("schema_version") != "1.0":
        raise ValueError("Manifest schema_version must be '1.0'.")

    defaults = data.get("defaults", {})
    config = PipelineConfig(
        game_id=_required(defaults, "game_id"),
        game_name=_optional_string(defaults.get("game_name")),
        edition_id=_optional_string(defaults.get("edition_id")),
        expansion_id=_optional_string(defaults.get("expansion_id")),
        player_count=_parse_player_count(defaults.get("player_count")),
        language=_optional_string(defaults.get("language")) or "en",
        chunk_size=int(defaults.get("chunk_size", 1800)),
        chunk_overlap=int(defaults.get("chunk_overlap", 200)),
    )
    if config.chunk_size < 1 or config.chunk_overlap < 0:
        raise ValueError("chunk_size must be positive and chunk_overlap non-negative.")
    if config.chunk_overlap >= config.chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size.")

    sources: list[Source] = []
    seen: set[str] = set()
    for item in data.get("sources", []):
        source_id = _required(item, "source_id")
        if source_id in seen:
            raise ValueError(f"Duplicate source_id: {source_id}")
        seen.add(source_id)
        sources.append(
            Source(
                source_id=source_id,
                title=_required(item, "title"),
                url=_required(item, "source_url"),
                source_type=_required(item, "source_type"),
                authority=_required(item, "authority"),
                source_version=_optional_string(item.get("source_version")),
                local_path=_required(item, "local_path"),
                approved=bool(item.get("approved", False)),
                source_name=_optional_string(item.get("source_name")),
                document_id=_optional_string(item.get("document_id")),
                edition_id=_optional_override(item, defaults, "edition_id"),
                expansion_id=_optional_override(item, defaults, "expansion_id"),
                player_count=_parse_player_count(_value_or_default(item, defaults, "player_count")),
                fetch_enabled=bool(item.get("fetch_enabled", False)),
            )
        )
    return config, sources


def validate_source(source: Source, manifest_dir: Path) -> Path:
    """Validate approval/provenance and return the source's local file path."""
    if not source.approved:
        raise ValueError(f"Source {source.source_id!r} is not approved in the manifest.")
    parsed = urlparse(source.url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError(f"Source {source.source_id!r} needs an approved HTTP(S) source_url.")
    if source.authority not in {"official", "unofficial"}:
        raise ValueError(f"Unsupported authority for {source.source_id!r}: {source.authority}")
    if not source.local_path:
        raise ValueError(f"Source {source.source_id!r} needs a local_path.")
    local_path = Path(source.local_path)
    if not local_path.is_absolute():
        local_path = manifest_dir / local_path
    return local_path.resolve()


def _required(item: dict, key: str) -> str:
    value = _optional_string(item.get(key))
    if not value:
        raise ValueError(f"Manifest is missing required field {key!r}.")
    return value


def _optional_string(value) -> str | None:
    if value is None or value == "":
        return None
    return str(value).strip() or None


def _optional_override(item: dict, defaults: dict, key: str) -> str | None:
    value = item[key] if key in item else defaults.get(key)
    return _optional_string(value)


def _value_or_default(item: dict, defaults: dict, key: str):
    return item[key] if key in item else defaults.get(key)


def _parse_player_count(value) -> PlayerCount | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("player_count must be null or an object with min and max.")
    minimum = value.get("min")
    maximum = value.get("max")
    if not isinstance(minimum, int) or not isinstance(maximum, int) or minimum < 1 or maximum < minimum:
        raise ValueError("player_count requires positive integer min/max values with min <= max.")
    return PlayerCount(minimum, maximum)
