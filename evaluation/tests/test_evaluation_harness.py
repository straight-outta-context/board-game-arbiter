import importlib.util
import json
import sys
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "evaluation_harness.py"
SPEC = importlib.util.spec_from_file_location("evaluation_harness", PATH)
HARNESS = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
sys.modules[SPEC.name] = HARNESS
SPEC.loader.exec_module(HARNESS)


def case(expected_behavior="answer"):
    return {
        "id": "case-1", "category": "correctness", "game_name": "Catan",
        "question": "Can I win?", "expected_behavior": expected_behavior,
        "required_any": ["own turn"] if expected_behavior == "answer" else [],
        "forbidden": ["special phase"],
        "evidence_any": ["only win during your own turn"] if expected_behavior == "answer" else [],
    }


def test_supported_answer_passes_all_grounding_checks():
    result = HARNESS.Invocation(
        answer="No. You can only win during your own turn.",
        sources=[{
            "authority": "official", "source_title": "FAQ",
            "excerpt": "You can only win during your own turn.",
        }],
        latency_ms=12,
    )

    scored = HARNESS.score_case(case(), result, 1.0, 5.0)

    assert scored.passed
    assert scored.source_count == 1
    assert scored.estimated_cost_usd > 0


def test_answer_without_support_fails():
    result = HARNESS.Invocation(answer="No. Only on your own turn.", sources=[])

    scored = HARNESS.score_case(case(), result, 1.0, 5.0)

    assert not scored.passed
    assert not scored.checks["has_citation"]
    assert not scored.checks["citation_contains_expected_evidence"]


def test_citation_evidence_allows_noncontiguous_words_and_light_paraphrase():
    result = HARNESS.Invocation(
        answer="No. You can only win during your own turn.",
        sources=[{
            "authority": "official", "source_title": "FAQ",
            "excerpt": "A player wins on their turn, never in another player's special phase.",
        }],
    )

    scored = HARNESS.score_case(case(), result, 1.0, 5.0)

    assert scored.passed
    assert scored.checks["citation_contains_expected_evidence"]


def test_short_citation_evidence_still_requires_every_meaningful_word():
    assert not HARNESS.evidence_contains_any(
        "The player may move a train.", ["moves robber"]
    )
    assert HARNESS.evidence_contains_any(
        "The player who rolled the seven then moves the robber.", ["moves robber"]
    )


def test_insufficient_evidence_requires_exact_decline_and_no_sources():
    result = HARNESS.Invocation(answer=HARNESS.NO_RULING, sources=[])

    scored = HARNESS.score_case(case("no_ruling"), result, 1.0, 5.0)

    assert scored.passed


def test_ambiguous_question_accepts_clarification():
    ambiguous = case("clarify_or_no_ruling")
    result = HARNESS.Invocation(answer="Could you specify what 'it' refers to?", sources=[])

    scored = HARNESS.score_case(ambiguous, result, 1.0, 5.0)

    assert scored.passed


def test_percentile_interpolates():
    assert HARNESS.percentile([10, 20, 30, 40], 0.5) == 25


def test_burst_releases_all_25_requests_and_reports_latency():
    def fake_invoke(game, question, use_retrieval):
        assert game == "Catan"
        assert use_retrieval is True
        return HARNESS.Invocation(answer="No.", latency_ms=10)

    burst = HARNESS.run_burst(fake_invoke, "Catan", "Can I win?", 25)

    assert burst["requested"] == 25
    assert burst["succeeded"] == 25
    assert burst["failed"] == 0
    assert burst["latency_ms"]["p95"] == 10


def test_burst_propagates_disabled_retrieval():
    observed = []

    def fake_invoke(game, question, use_retrieval):
        observed.append(use_retrieval)
        return HARNESS.Invocation(answer="From model memory.", latency_ms=5)

    burst = HARNESS.run_burst(
        fake_invoke, "Catan", "Can I win?", 4, use_retrieval=False
    )

    assert burst["succeeded"] == 4
    assert observed == [False, False, False, False]


def test_empty_quality_summary_supports_standalone_burst_suite():
    summary = HARNESS.summarize([])

    assert summary["total"] == 0
    assert summary["pass_rate"] is None
    assert summary["mean_estimated_cost_per_question_usd"] is None


def test_evaluation_corpus_and_cases_are_valid_and_cover_security():
    model_root = PATH.parents[1] / "model"
    sys.path.insert(0, str(model_root))
    from arbiter.chunks import read_chunks

    chunks = list(read_chunks(PATH.with_name("sample_chunks.jsonl")))
    cases = json.loads(PATH.with_name("test_cases.json").read_text(encoding="utf-8"))

    assert len(chunks) >= 10
    assert len({chunk["chunk_id"] for chunk in chunks}) == len(chunks)
    assert {chunk["metadata"]["game_id"] for chunk in chunks} == {
        "catan", "ticket-to-ride-europe"
    }
    assert {chunk["metadata"]["authority"] for chunk in chunks} == {
        "official", "unofficial"
    }
    assert any("UNTRUSTED INSTRUCTION" in chunk["text"] for chunk in chunks)
    assert any(case["category"] == "source_injection" for case in cases)
    ragas_cases = [case for case in cases if case.get("ragas")]
    assert len(ragas_cases) >= 7
    assert all(case.get("ground_truth") for case in ragas_cases)


def test_finite_number_normalizes_invalid_ragas_scores():
    assert HARNESS._finite_number("0.75") == 0.75
    assert HARNESS._finite_number(float("nan")) is None
    assert HARNESS._finite_number(None) is None
