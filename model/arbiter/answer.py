"""The backend's public functions: answer_question and list_games."""

from . import config, generate, retrieve
from .generate import NO_RULING

UNOFFICIAL_PREFIX = "I found no official ruling in my sources. Unofficial ruling: "

# Fields copied as-is from a chunk's metadata into a citation.
COPIED_FIELDS = (
    "authority",
    "source_title",
    "source_type",
    "source_url",
    "source_version",
    "section",
    "page",
)


def find_game(game_name):
    """Return (game_id, display name) for a name or ID, ignoring case; else None."""
    wanted = (game_name or "").strip().lower()
    for game_id, display_name in config.GAMES.items():
        if wanted in (game_id.lower(), display_name.lower()):
            return game_id, display_name
    return None


def list_games():
    """Display names of the games that can be asked about."""
    return sorted(config.GAMES.values())


def to_source(chunk):
    """Turn one of Mae's chunks into one of Cameron's source citations."""
    metadata = chunk["metadata"]
    source = {"source_name": metadata.get("source_id")}
    source.update({field: metadata.get(field) for field in COPIED_FIELDS})
    source["excerpt"] = chunk["text"]
    return source


def _response(game_name, answer, sources=()):
    return {"game_name": game_name, "answer": answer, "sources": list(sources)}


def answer_question(game_name, query, history=None, use_retrieval=True):
    """Answer a rules question for one game.

    Returns {"game_name", "answer", "sources"}. An unknown game or a question
    the sources do not cover is not an error: it gets the NO_RULING sentence
    and no sources.

    history is an optional list of earlier turns, each
    {"role": "user" | "assistant", "content": str}.
    use_retrieval=False is the evaluation baseline: no passages, no sources.
    """
    game = find_game(game_name)
    if game is None:
        return _response(game_name, NO_RULING)
    game_id, display_name = game

    if not use_retrieval:
        ruling = generate.generate(display_name, query, None, history)
        return _response(display_name, ruling["answer"])

    passages = retrieve.retrieve(query, game_id)
    if not passages:
        return _response(display_name, NO_RULING)

    ruling = generate.generate(display_name, query, passages, history)
    used = []
    for number in ruling["used_passages"]:
        if 1 <= number <= len(passages) and passages[number - 1] not in used:
            used.append(passages[number - 1])

    # A ruling that cites nothing is not grounded, so it is not passed on.
    if not used:
        return _response(display_name, NO_RULING)

    answer = ruling["answer"]
    only_unofficial = all(c["metadata"].get("authority") != "official" for c in used)
    if only_unofficial and "unofficial" not in answer.lower():
        answer = UNOFFICIAL_PREFIX + answer
    return _response(display_name, answer, [to_source(chunk) for chunk in used])
