"""Unit tests for the ingest package: metadata checks, normalizing, chunking."""

import pytest

from board_game_arbiter_ingest.chunk import make_chunks
from board_game_arbiter_ingest.models import ChunkingConfig, DocumentMetadata, TextBlock
from board_game_arbiter_ingest.normalize import normalize_text

BASE = {
    "document_id": "doc_1",
    "game_id": "catan",
    "source_id": "src_1",
    "source_title": "Catan Rules",
    "authority": "official",
}


def metadata(**overrides):
    return DocumentMetadata.from_mapping({**BASE, **overrides})


# --- DocumentMetadata ------------------------------------------------------------


def test_metadata_defaults():
    meta = metadata()
    assert meta.language == "en"
    assert meta.player_count is None
    assert meta.as_dict()["player_count"] is None


def test_document_id_argument_wins_over_mapping():
    meta = DocumentMetadata.from_mapping(BASE, document_id="doc_override")
    assert meta.document_id == "doc_override"


@pytest.mark.parametrize("field", ["document_id", "game_id", "source_id", "source_title", "authority"])
@pytest.mark.parametrize("value", [None, ""])
def test_metadata_requires_fields(field, value):
    with pytest.raises(ValueError, match=field):
        DocumentMetadata.from_mapping({**BASE, field: value})


def test_metadata_rejects_unknown_authority():
    with pytest.raises(ValueError, match="authority"):
        metadata(authority="sort-of")


def test_metadata_accepts_player_count():
    meta = metadata(player_count={"min": 3, "max": 4})
    assert meta.as_dict()["player_count"] == {"min": 3, "max": 4}


@pytest.mark.parametrize(
    "player_count",
    [{"min": 3}, {"max": 4}, {"min": 0, "max": 4}, {"min": 5, "max": 4}, {"min": "3", "max": 4}, [3, 4]],
)
def test_metadata_rejects_bad_player_count(player_count):
    with pytest.raises(ValueError, match="player_count"):
        metadata(player_count=player_count)


# --- normalize_text --------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  hello   world  ", "hello world"),
        ("re-\nsource", "resource"),
        ("soft­hyphen", "softhyphen"),
        ("a\n\n\n\nb", "a\n\nb"),
        ("line one \n  line two", "line one\nline two"),
        ("é", "é"),
    ],
)
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


# --- make_chunks -----------------------------------------------------------------


def test_chunks_carry_metadata_and_position():
    blocks = [TextBlock("Setup", section="Setup", page=1), TextBlock("Place the robber.", section="Setup", page=1)]
    chunks = make_chunks(blocks, metadata(), ChunkingConfig())
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["text"] == "Setup\n\nPlace the robber."
    assert chunk["metadata"]["game_id"] == "catan"
    assert chunk["metadata"]["section"] == "Setup"
    assert chunk["metadata"]["page"] == 1
    assert chunk["metadata"]["chunk_index"] == 1
    assert len(chunk["metadata"]["content_sha256"]) == 64


def test_chunks_split_on_page_and_section_changes():
    blocks = [
        TextBlock("Setup text.", section="Setup", page=1),
        TextBlock("More setup.", section="Setup", page=2),
        TextBlock("Trading text.", section="Trading", page=2),
    ]
    chunks = make_chunks(blocks, metadata(), ChunkingConfig())
    assert [(c["metadata"]["section"], c["metadata"]["page"]) for c in chunks] == [
        ("Setup", 1),
        ("Setup", 2),
        ("Trading", 2),
    ]


def test_chunk_ids_are_stable_and_unique():
    blocks = [TextBlock(f"Rule {n} " + "word " * 50, section="Rules", page=1) for n in range(10)]
    config = ChunkingConfig(chunk_size=300, chunk_overlap=50)
    first = make_chunks(blocks, metadata(), config)
    second = make_chunks(blocks, metadata(), config)
    ids = [c["chunk_id"] for c in first]
    assert ids == [c["chunk_id"] for c in second]
    assert len(set(ids)) == len(ids)
    # A different document gets different ids for the same text.
    other = make_chunks(blocks, metadata(document_id="doc_2"), config)
    assert not set(ids) & {c["chunk_id"] for c in other}


def test_chunks_respect_size_and_overlap():
    blocks = [TextBlock(f"Sentence number {n} about building roads.", section="Rules", page=1) for n in range(40)]
    chunks = make_chunks(blocks, metadata(), ChunkingConfig(chunk_size=200, chunk_overlap=60))
    assert len(chunks) > 1
    assert all(len(c["text"]) <= 200 for c in chunks)
    # Each chunk starts with the last words of the one before it. The overlap is
    # rejoined with single spaces, so compare words rather than raw text.
    for previous, current in zip(chunks, chunks[1:]):
        overlap = current["text"].split("\n\n")[0].split()
        assert previous["text"].split()[-len(overlap):] == overlap
        assert len(" ".join(overlap)) <= 60


def test_one_long_block_is_split_by_words():
    blocks = [TextBlock("word " * 200, section="Rules", page=1)]
    chunks = make_chunks(blocks, metadata(), ChunkingConfig(chunk_size=100, chunk_overlap=20))
    assert len(chunks) > 1
    assert all(len(c["text"]) <= 100 for c in chunks)


def test_empty_blocks_make_no_chunks():
    blocks = [TextBlock("   "), TextBlock("\n\n")]
    assert make_chunks(blocks, metadata(), ChunkingConfig()) == []
