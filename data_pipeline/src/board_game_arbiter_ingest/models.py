"""Shared data structures for manifests and API-triggered processing."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TextBlock:
    text: str
    section: str | None = None
    page: int | None = None
    keep_together: bool = False
    kind: str | None = None


@dataclass(frozen=True)
class PlayerCount:
    min: int
    max: int

    def as_dict(self) -> dict[str, int]:
        return {"min": self.min, "max": self.max}


@dataclass(frozen=True)
class DocumentMetadata:
    """Normalized metadata passed to the processing core by CLI or API."""

    document_id: str
    game_id: str
    source_id: str
    source_title: str
    authority: str
    game_name: str | None = None
    edition_id: str | None = None
    expansion_id: str | None = None
    player_count: PlayerCount | None = None
    language: str = "en"
    source_name: str | None = None
    source_type: str | None = None
    source_url: str | None = None
    source_version: str | None = None
    retrieved_at: str | None = None

    @classmethod
    def from_mapping(cls, data: dict[str, Any], document_id: str | None = None) -> "DocumentMetadata":
        def optional_string(name: str) -> str | None:
            value = data.get(name)
            if value is None or value == "":
                return None
            return str(value)

        resolved_document_id = document_id or optional_string("document_id")
        required = {
            "document_id": resolved_document_id,
            "game_id": optional_string("game_id"),
            "source_id": optional_string("source_id"),
            "source_title": optional_string("source_title"),
            "authority": optional_string("authority"),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(f"Missing required document metadata: {', '.join(missing)}")

        authority = str(required["authority"])
        if authority not in {"official", "unofficial"}:
            raise ValueError("authority must be 'official' or 'unofficial'.")

        player_count_data = data.get("player_count")
        player_count = None
        if player_count_data is not None:
            if not isinstance(player_count_data, dict):
                raise ValueError("player_count must be null or an object with min and max.")
            minimum = player_count_data.get("min")
            maximum = player_count_data.get("max")
            if not isinstance(minimum, int) or not isinstance(maximum, int) or minimum < 1 or maximum < minimum:
                raise ValueError("player_count requires positive integer min/max values with min <= max.")
            player_count = PlayerCount(minimum, maximum)

        return cls(
            document_id=str(required["document_id"]),
            game_id=str(required["game_id"]),
            source_id=str(required["source_id"]),
            source_title=str(required["source_title"]),
            authority=authority,
            game_name=optional_string("game_name"),
            edition_id=optional_string("edition_id"),
            expansion_id=optional_string("expansion_id"),
            player_count=player_count,
            language=optional_string("language") or "en",
            source_name=optional_string("source_name"),
            source_type=optional_string("source_type"),
            source_url=optional_string("source_url"),
            source_version=optional_string("source_version"),
            retrieved_at=optional_string("retrieved_at"),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "game_id": self.game_id,
            "game_name": self.game_name,
            "edition_id": self.edition_id,
            "expansion_id": self.expansion_id,
            "player_count": self.player_count.as_dict() if self.player_count else None,
            "language": self.language,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "source_type": self.source_type,
            "authority": self.authority,
            "source_title": self.source_title,
            "source_url": self.source_url,
            "source_version": self.source_version,
            "retrieved_at": self.retrieved_at,
        }


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    url: str
    source_type: str
    authority: str
    source_version: str | None
    local_path: str
    approved: bool
    source_name: str | None = None
    document_id: str | None = None
    edition_id: str | None = None
    expansion_id: str | None = None
    player_count: PlayerCount | None = None
    fetch_enabled: bool = False


@dataclass(frozen=True)
class PipelineConfig:
    game_id: str
    game_name: str | None
    edition_id: str | None
    expansion_id: str | None
    player_count: PlayerCount | None
    language: str
    chunk_size: int
    chunk_overlap: int


@dataclass(frozen=True)
class ChunkingConfig:
    chunk_size: int = 1800
    chunk_overlap: int = 200
