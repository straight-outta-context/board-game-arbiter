"""Immutable runtime settings for one evaluated RAG version."""

from dataclasses import dataclass, replace

from . import config


@dataclass(frozen=True)
class ModelSettings:
    version: int | None = None
    prompt_arn: str | None = None
    answer_model_id: str = config.ANSWER_MODEL_ID
    prompt_version: str = config.PROMPT_VERSION
    top_k: int = config.TOP_K
    temperature: float = config.TEMPERATURE
    max_tokens: int = config.MAX_TOKENS
    git_commit: str | None = None
    prompt_sha256: str | None = None
    routing_role: str = "default"

    @classmethod
    def defaults(cls):
        return cls()

    @classmethod
    def from_registry(cls, values):
        known = {field for field in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in values.items() if key in known})

    def with_version(self, version):
        return replace(self, version=int(version))

    def as_routing_role(self, role):
        return replace(self, routing_role=role)
