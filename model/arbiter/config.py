"""Every setting the backend uses, in one place.

Environment variables override the defaults so the same code runs in a
personal account, in dev and in prod.
"""

import json
import os
from pathlib import Path

REGION = os.environ.get("AWS_REGION", "us-east-1")

# The question and the chunks must be embedded with the same model and size.
EMBED_MODEL_ID = "amazon.titan-embed-text-v2:0"
EMBED_DIMENSIONS = 1024

ANSWER_MODEL_ID = os.environ.get(
    "ARBITER_ANSWER_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0"
)
PROMPT_VERSION = "v1"
TEMPERATURE = 0.0
MAX_TOKENS = 600

VECTOR_BUCKET = os.environ.get("ARBITER_VECTOR_BUCKET", "bga-dev-vectors")
VECTOR_INDEX = os.environ.get("ARBITER_VECTOR_INDEX", "rules-chunks")
TOP_K = int(os.environ.get("ARBITER_TOP_K", "5"))

# The registry version in use. None means the settings above, as written here.
MODEL_VERSION = None


def use_version(version, client=None):
    """Replace the answer settings with a registered version's (see registry.py).

    version is a number, or "approved" for the newest approved version. A
    version that cannot be read raises: better no answer than one from the
    wrong version.
    """
    from . import registry

    settings = registry.load(version, client)
    globals().update(
        MODEL_VERSION=settings.pop("version"),
        **{name.upper(): value for name, value in settings.items()},
    )


if os.environ.get("ARBITER_MODEL_VERSION"):
    use_version(os.environ["ARBITER_MODEL_VERSION"])

# game_id (Mae's chunks) -> display name (Cameron's API).
GAMES = json.loads(Path(__file__).with_name("games.json").read_text(encoding="utf-8"))
