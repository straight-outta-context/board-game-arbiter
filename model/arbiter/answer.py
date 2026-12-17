"""The backend's public functions: answer_question and list_games."""

import json
import logging
import time

from . import config, generate, retrieve, routing, telemetry
from .generate import NO_RULING

# One JSON line per answer, for monitoring. Lambda only shows warnings unless
# the level is set here; in Lambda the line lands in the CloudWatch log group.
logger = logging.getLogger("arbiter")
logger.setLevel(logging.INFO)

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


def to_source(chunk, excerpt=None):
    """Turn one of the rag chunks into one of the llm's source citations."""
    metadata = chunk["metadata"]
    source = {"source_name": metadata.get("source_name") or metadata.get("source_id")}
    source.update({field: metadata.get(field) for field in COPIED_FIELDS})
    source["excerpt"] = chunk["text"] if excerpt is None else excerpt
    return source


def _validated_excerpts(ruling, used, passages):
    """Use a model quote when its words match; otherwise use the full chunk."""
    excerpts = {}
    for item in ruling.get("passage_excerpts", []):
        if not isinstance(item, dict):
            continue
        number, excerpt = item.get("passage_number"), item.get("excerpt")
        if (isinstance(number, int) and not isinstance(number, bool)
                and isinstance(excerpt, str) and excerpt.strip()
                and number in used and 1 <= number <= len(passages)
                and _quote_matches(excerpt, passages[number - 1]["text"])):
            excerpts[number] = excerpt
    for number in used:
        if number not in excerpts:
            excerpts[number] = passages[number - 1]["text"]
    return excerpts


def _quote_matches(excerpt, passage):
    """Match exact words in order while ignoring whitespace and punctuation."""
    import re
    words = lambda text: re.findall(r"\w+", text.casefold())
    quoted_words = words(excerpt)
    passage_words = words(passage)
    if not quoted_words or len(quoted_words) > len(passage_words):
        return False
    width = len(quoted_words)
    return any(passage_words[start:start + width] == quoted_words
               for start in range(len(passage_words) - width + 1))


def _response(game_name, answer, sources=()):
    return {"game_name": game_name, "answer": answer, "sources": list(sources)}


def _timed(log, name, function, *args):
    """Call the function and record how long it took, in milliseconds."""
    started = time.perf_counter()
    try:
        return function(*args)
    finally:
        log[name] = round((time.perf_counter() - started) * 1000)


def answer_question(game_name, query, history=None, use_retrieval=True, settings=None):
    """Answer a rules question for one game.

    Returns {"game_name", "answer", "sources"}. An unknown game or a question
    the sources do not cover is not an error: it gets the NO_RULING sentence
    and no sources.

    history is an optional list of earlier turns, each
    {"role": "user" | "assistant", "content": str}.
    use_retrieval=False is the evaluation baseline: no passages, no sources.

    Every call writes one JSON log line (see README, "What gets logged").
    """
    settings = settings or routing.select_settings()
    log = {
        "event": "answer",
        "outcome": "no_ruling",
        "game_id": None,
        "use_retrieval": use_retrieval,
        "question": query,
        "model_version": settings.version,
        "model_id": settings.answer_model_id,
        "prompt_version": settings.prompt_arn or settings.prompt_version,
    }
    try:
        return _timed(
            log, "total_ms", _answer,
            game_name, query, history, use_retrieval, settings, log,
        )
    except Exception as error:
        log["outcome"] = "error"
        log["error"] = type(error).__name__
        code = ((getattr(error, "response", {}) or {}).get("Error", {}) or {}).get("Code")
        configuration_codes = {"ValidationException", "ResourceNotFoundException", "AccessDeniedException"}
        log["error_kind"] = (
            "configuration"
            if isinstance(error, (LookupError, ValueError, KeyError, TypeError))
            or code in configuration_codes
            else "dependency"
        )
        raise
    finally:
        logger.info(json.dumps(log))
        telemetry.publish_answer(log)
        telemetry.publish_candidate(settings, log)


def _answer(game_name, query, history, use_retrieval, settings, log):
    """The steps of answer_question. Fills in log as it goes."""
    game = find_game(game_name)
    if game is None:
        log["outcome"] = "unknown_game"
        return _response(game_name, NO_RULING)
    game_id, display_name = game
    log["game_id"] = game_id

    if not use_retrieval:
        ruling = _timed(
            log, "generate_ms", generate.generate,
            display_name, query, None, history, settings,
        )
        log.update(ruling.get("usage") or {}, outcome="baseline")
        return _response(display_name, ruling["answer"])

    passages = _timed(log, "retrieve_ms", retrieve.retrieve, query, game_id, settings.top_k)
    log["retrieved"] = len(passages)
    log["distances"] = [chunk.get("distance") for chunk in passages]
    if not passages:
        log["no_ruling_reason"] = "no_passages"
        return _response(display_name, NO_RULING)

    ruling = _timed(
        log, "generate_ms", generate.generate,
        display_name, query, passages, history, settings,
    )
    log.update(ruling.get("usage") or {}, stop_reason=ruling.get("stop_reason"))
    used = []
    used_numbers = []
    for number in ruling["used_passages"]:
        in_range = isinstance(number, int) and 1 <= number <= len(passages)
        if in_range and number not in used_numbers:
            used.append(passages[number - 1])
            used_numbers.append(number)

    # A ruling that cites nothing is not grounded, so it is not passed on.
    # Nor are sources shown under a reply that says there is no ruling.
    answer = ruling["answer"]
    if not used or NO_RULING in answer:
        log["no_ruling_reason"] = "declined" if NO_RULING in answer else "uncited"
        return _response(display_name, NO_RULING)

    only_unofficial = all(c["metadata"].get("authority") != "official" for c in used)
    if only_unofficial and "unofficial" not in answer.lower():
        answer = UNOFFICIAL_PREFIX + answer
    log["outcome"] = "unofficial" if only_unofficial else "answered"
    log["cited_chunk_ids"] = [chunk["chunk_id"] for chunk in used]
    excerpts = _validated_excerpts(ruling, used_numbers, passages)
    sources = []
    for chunk, number in zip(used, used_numbers):
        source = to_source(chunk, excerpts.get(number, ""))
        sources.append(source)
    return _response(display_name, answer, sources)
