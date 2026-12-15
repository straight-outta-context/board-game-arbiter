"""Tests for the RAG backend. No AWS access is needed: retrieval and the
model are replaced with fakes. Run with: python -m pytest model/tests -v"""

import io
import json
from pathlib import Path

import pytest

from arbiter import answer, chunks, config, generate, handler, index, registry, retrieve, routing, telemetry
from arbiter.generate import NO_RULING
from arbiter.settings import ModelSettings

SAMPLE_PATH = Path(__file__).with_name("sample_chunks.jsonl")
SAMPLES = {c["chunk_id"]: c for c in chunks.read_chunks(SAMPLE_PATH)}
FAQ = SAMPLES["catan-base-en-faq-victory-001"]          # Representative FAQ chunk fixture
SETTLEMENTS = SAMPLES["sample-catan-rules-settlements-001"]
FORUM = SAMPLES["sample-catan-forum-trade-001"]          # unofficial

SOURCE_FIELDS = {
    "source_name", "authority", "source_title", "source_type", "source_url",
    "source_version", "section", "page", "excerpt",
}


@pytest.fixture
def fake_backend(monkeypatch):
    """Replace retrieval and generation. Returns a dict to set what they give back."""
    state = {"passages": [], "ruling": {"answer": "", "used_passages": []}, "calls": []}

    def fake_retrieve(query, game_id, top_k=None):
        state["calls"].append(("retrieve", game_id))
        return state["passages"]

    def fake_generate(game_name, query, passages=None, history=None, settings=None):
        state["calls"].append(("generate", passages))
        return state["ruling"]

    monkeypatch.setattr(retrieve, "retrieve", fake_retrieve)
    monkeypatch.setattr(generate, "generate", fake_generate)
    return state


# --- chunks -----------------------------------------------------------------

def test_sample_file_loads_and_includes_faq_chunk_fixture():
    assert len(SAMPLES) == 5
    assert FAQ["metadata"]["game_id"] == "catan"


def test_parse_accepts_one_object_an_array_or_json_lines():
    one = json.dumps(FAQ, indent=2)
    assert chunks.parse_chunks(one) == [FAQ]
    assert chunks.parse_chunks(json.dumps([FAQ, FORUM])) == [FAQ, FORUM]
    assert chunks.parse_chunks(json.dumps(FAQ) + "\n" + json.dumps(FORUM) + "\n") == [FAQ, FORUM]


def test_chunk_missing_required_fields_is_rejected_by_name():
    bad = {"chunk_id": "x-1", "text": "", "metadata": {"game_id": "catan"}}
    with pytest.raises(ValueError) as error:
        chunks.check_chunk(bad)
    message = str(error.value)
    assert "x-1" in message
    for name in ("text", "metadata.authority", "metadata.source_title"):
        assert name in message


# --- citations --------------------------------------------------------------

def test_ingestion_chunk_maps_to_api_source_fields():
    source = answer.to_source(FAQ)

    assert set(source) == SOURCE_FIELDS
    assert source["authority"] == "official"
    assert source["source_title"] == "CATAN Basegame FAQ"
    assert source["source_name"] == "catan-official-basegame-faq"
    assert source["section"] == "Victory Conditions"
    assert source["page"] is None
    assert source["excerpt"] == FAQ["text"]


def test_source_name_prefers_the_chunks_own_source_name():
    named = {**FAQ, "metadata": {**FAQ["metadata"], "source_name": "CATAN FAQ"}}

    assert answer.to_source(named)["source_name"] == "CATAN FAQ"


# --- answer_question --------------------------------------------------------

def test_answer_cites_only_the_passages_the_model_used(fake_backend):
    fake_backend["passages"] = [SETTLEMENTS, FAQ]
    quote = FAQ["text"][:80]
    fake_backend["ruling"] = {"answer": "No. Only on your own turn.", "used_passages": [2],
                              "passage_excerpts": [{"passage_number": 2, "excerpt": quote}]}

    response = answer.answer_question("catan", "Can I win in the special building phase?")

    assert response["game_name"] == "Catan"
    assert response["answer"] == "No. Only on your own turn."
    assert response["sources"] == [answer.to_source(FAQ, quote)]
    assert ("retrieve", "catan") in fake_backend["calls"]


def test_game_name_matches_ignoring_case(fake_backend):
    fake_backend["passages"] = [FAQ]
    fake_backend["ruling"] = {"answer": "No.", "used_passages": [1]}

    assert answer.answer_question("CATAN", "q")["game_name"] == "Catan"
    assert answer.answer_question("ticket to ride: europe", "q")["game_name"] == "Ticket to Ride: Europe"


def test_unknown_game_gets_no_ruling_without_calling_anything(fake_backend):
    response = answer.answer_question("Some Other Game", "Can I win?")

    assert response == {"game_name": "Some Other Game", "answer": NO_RULING, "sources": []}
    assert fake_backend["calls"] == []


def test_no_passages_found_gets_no_ruling(fake_backend):
    response = answer.answer_question("Catan", "How many sheep for a castle?")

    assert response["answer"] == NO_RULING
    assert response["sources"] == []


def test_ruling_that_cites_nothing_is_replaced_with_no_ruling(fake_backend):
    fake_backend["passages"] = [SETTLEMENTS]
    fake_backend["ruling"] = {"answer": "Probably yes, from memory.", "used_passages": []}

    response = answer.answer_question("Catan", "How many sheep for a castle?")

    assert response["answer"] == NO_RULING
    assert response["sources"] == []


def test_passage_numbers_out_of_range_or_repeated_are_ignored(fake_backend):
    fake_backend["passages"] = [SETTLEMENTS, FAQ]
    fake_backend["ruling"] = {"answer": "No.", "used_passages": [2, 2, 0, 9]}

    response = answer.answer_question("Catan", "q")

    assert response["sources"] == [answer.to_source(FAQ)]


def test_passage_numbers_that_are_not_integers_are_ignored(fake_backend):
    fake_backend["passages"] = [SETTLEMENTS, FAQ]
    fake_backend["ruling"] = {"answer": "No.", "used_passages": ["2", None, 1.5, 2]}

    response = answer.answer_question("Catan", "q")

    assert response["sources"] == [answer.to_source(FAQ)]


def test_no_ruling_reply_that_still_cites_passages_shows_no_sources(fake_backend):
    fake_backend["passages"] = [SETTLEMENTS]
    fake_backend["ruling"] = {"answer": NO_RULING, "used_passages": [1]}

    response = answer.answer_question("Catan", "How many sheep for a castle?")

    assert response["answer"] == NO_RULING
    assert response["sources"] == []


def test_ruling_from_unofficial_sources_only_is_labeled(fake_backend):
    fake_backend["passages"] = [FORUM]
    fake_backend["ruling"] = {"answer": "Each trade needs a card each way.", "used_passages": [1]}

    response = answer.answer_question("Catan", "Can I give cards away?")

    assert response["answer"].startswith(answer.UNOFFICIAL_PREFIX)
    assert response["sources"][0]["authority"] == "unofficial"


def test_official_ruling_is_not_labeled_unofficial(fake_backend):
    fake_backend["passages"] = [FAQ, FORUM]
    fake_backend["ruling"] = {"answer": "No.", "used_passages": [1, 2]}

    assert answer.answer_question("Catan", "q")["answer"] == "No."


def test_invalid_quote_is_omitted_when_multiple_sources_are_used(fake_backend):
    fake_backend["passages"] = [FAQ, FORUM]
    fake_backend["ruling"] = {
        "answer": "No.", "used_passages": [1, 2],
        "passage_excerpts": [{"passage_number": 1, "excerpt": "invented quote"}],
    }
    sources = answer.answer_question("Catan", "q")["sources"]
    assert sources[0]["excerpt"] == ""
    assert sources[1]["excerpt"] == ""


def test_invalid_quote_falls_back_to_full_chunk_for_only_source(fake_backend):
    fake_backend["passages"] = [FAQ]
    fake_backend["ruling"] = {
        "answer": "No.", "used_passages": [1],
        "passage_excerpts": [{"passage_number": 1, "excerpt": "invented quote"}],
    }
    assert answer.answer_question("Catan", "q")["sources"][0]["excerpt"] == FAQ["text"]


def test_baseline_skips_retrieval_and_returns_no_sources(fake_backend):
    fake_backend["ruling"] = {"answer": "From memory: no.", "used_passages": []}

    response = answer.answer_question("Catan", "q", use_retrieval=False)

    assert response["answer"] == "From memory: no."
    assert response["sources"] == []
    assert fake_backend["calls"] == [("generate", None)]


def test_list_games_returns_display_names():
    assert answer.list_games() == ["Catan", "Ticket to Ride: Europe"]


# --- monitoring log ---------------------------------------------------------

def logged(caplog):
    """The JSON log lines answer_question wrote during the test."""
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "arbiter"]


def test_an_answer_writes_one_log_line_with_its_measurements(fake_backend, caplog):
    fake_backend["passages"] = [{**SETTLEMENTS, "distance": 0.4}, {**FAQ, "distance": 0.2}]
    fake_backend["ruling"] = {
        "answer": "No.", "used_passages": [2],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }

    answer.answer_question("Catan", "Can I win in the special building phase?")

    [line] = logged(caplog)
    assert line["event"] == "answer" and line["outcome"] == "answered"
    assert line["game_id"] == "catan" and line["use_retrieval"] is True
    assert line["question"] == "Can I win in the special building phase?"
    assert line["retrieved"] == 2 and line["distances"] == [0.4, 0.2]
    assert line["cited_chunk_ids"] == [FAQ["chunk_id"]]
    assert line["input_tokens"] == 120 and line["output_tokens"] == 30
    assert line["prompt_version"] and line["model_id"]
    for timing in ("retrieve_ms", "generate_ms", "total_ms"):
        assert line[timing] >= 0


def test_no_ruling_unknown_game_and_errors_are_logged_by_outcome(fake_backend, caplog, monkeypatch):
    answer.answer_question("Catan", "How many sheep for a castle?")
    answer.answer_question("Some Other Game", "Can I win?")

    def broken_retrieve(query, game_id, top_k=None):
        raise RuntimeError("index unreachable")

    monkeypatch.setattr(retrieve, "retrieve", broken_retrieve)
    with pytest.raises(RuntimeError):
        answer.answer_question("Catan", "q")

    lines = logged(caplog)
    assert [line["outcome"] for line in lines] == ["no_ruling", "unknown_game", "error"]
    assert lines[2]["error"] == "RuntimeError"


# --- prompt and model call --------------------------------------------------

class FakeConverse:
    def __init__(self, content):
        self.content, self.request = content, None

    def converse(self, **request):
        self.request = request
        return {
            "output": {"message": {"content": self.content}},
            "usage": {"inputTokens": 120, "outputTokens": 30},
        }


def test_grounded_prompt_numbers_passages_and_demands_grounding():
    quote = FAQ["text"][:80]
    client = FakeConverse([{"toolUse": {"input": {"answer": "No.", "used_passages": [1],
        "passage_excerpts": [{"passage_number": 1, "excerpt": quote}]}}}])

    ruling = generate.generate("Catan", "Can I win?", [FAQ, FORUM], client=client)

    assert ruling == {
        "answer": "No.", "used_passages": [1],
        "passage_excerpts": [{"passage_number": 1, "excerpt": quote}],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }
    system = client.request["system"][0]["text"]
    user = client.request["messages"][-1]["content"][0]["text"]
    assert "Catan" in system and NO_RULING in system
    assert 'number="1" authority="official"' in user
    assert 'number="2" authority="unofficial"' in user
    assert FAQ["text"] in user and user.endswith("Question: Can I win?")
    assert client.request["toolConfig"]["toolChoice"] == {"tool": {"name": "give_ruling"}}
    assert "verbatim" in system


def test_baseline_prompt_has_no_passages_and_no_grounding_rules():
    client = FakeConverse([{"toolUse": {"input": {"answer": "No.", "used_passages": []}}}])

    generate.generate("Catan", "Can I win?", None, client=client)

    assert client.request["system"][0]["text"] == generate.BASE_PROMPT.format(game_name="Catan")
    assert client.request["messages"][-1]["content"][0]["text"] == "Question: Can I win?"


def test_history_turns_come_before_the_question():
    history = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "reply"}]

    messages = generate.build_messages("second", None, history)

    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[0]["content"] == [{"text": "first"}]


def test_reply_without_a_tool_call_becomes_no_ruling():
    client = FakeConverse([{"text": "I refuse."}])

    ruling = generate.generate("Catan", "q", [FAQ], client=client)

    assert ruling["answer"] == NO_RULING
    assert ruling["used_passages"] == []


# --- index and retrieve -----------------------------------------------------

class FakeBedrock:
    def invoke_model(self, modelId, body):
        self.last_body = json.loads(body)
        return {"body": io.BytesIO(json.dumps({"embedding": [0.1, 0.2]}).encode())}


class FakeVectors:
    def __init__(self):
        self.stored, self.query = [], None

    def put_vectors(self, vectorBucketName, indexName, vectors):
        self.stored.extend(vectors)

    def query_vectors(self, **query):
        self.query = query
        return {"vectors": [
            {"key": v["key"], "metadata": v["metadata"], "distance": 0.25}
            for v in self.stored
            if v["metadata"]["game_id"] == query["filter"]["game_id"]["$eq"]
        ]}


def test_indexed_chunks_come_back_from_retrieve_in_ingestion_shape():
    bedrock, vectors = FakeBedrock(), FakeVectors()

    written = index.index_chunks(SAMPLES.values(), bedrock=bedrock, vectors=vectors)
    found = retrieve.retrieve("Can I win?", "ticket-to-ride-europe", bedrock=bedrock, vectors=vectors)

    assert written == 5
    assert bedrock.last_body == {"inputText": "Can I win?", "dimensions": 1024, "normalize": True}
    assert vectors.query["filter"] == {"game_id": {"$eq": "ticket-to-ride-europe"}}
    assert [c["chunk_id"] for c in found] == ["sample-ttre-rules-stations-001"]
    stations = SAMPLES["sample-ttre-rules-stations-001"]
    assert found[0]["text"] == stations["text"]
    assert found[0]["metadata"] == stations["metadata"]
    assert found[0]["distance"] == 0.25


def test_null_metadata_is_dropped_and_text_is_stored_with_the_vector():
    vector = index.to_vector(FAQ, [0.1])

    assert vector["key"] == FAQ["chunk_id"]
    assert "page" not in vector["metadata"]
    assert vector["metadata"]["text"] == FAQ["text"]


def test_nested_metadata_is_flattened_because_the_index_rejects_objects():
    metadata = {**FAQ["metadata"], "player_count": {"min": 3, "max": 4}, "extra": {"a": 1}}

    stored = index.to_vector({**FAQ, "metadata": metadata}, [0.1])["metadata"]

    assert stored["player_count"] == "3-4"
    assert stored["extra"] == '{"a": 1}'
    assert stored["chunk_index"] == 1


def test_indexing_a_game_missing_from_games_json_fails():
    stranger = {**FAQ, "metadata": {**FAQ["metadata"], "game_id": "wingspan"}}

    with pytest.raises(ValueError, match="wingspan"):
        index.index_chunks([stranger], bedrock=FakeBedrock(), vectors=FakeVectors())


# --- handler ----------------------------------------------------------------

def test_chat_route_returns_the_contract_fields(fake_backend):
    fake_backend["passages"] = [FAQ]
    fake_backend["ruling"] = {"answer": "No.", "used_passages": [1]}
    event = {"rawPath": "/v1/chat", "body": json.dumps(
        {"game_name": "Catan", "query": "Can I win?", "conversation_id": None})}

    reply = handler.handler(event)
    body = json.loads(reply["body"])

    assert reply["statusCode"] == 200
    assert set(body) == {"request_id", "conversation_id", "game_name", "answer", "sources"}
    assert body["conversation_id"].startswith("conv_")
    assert body["sources"][0]["source_title"] == "CATAN Basegame FAQ"


def test_chat_route_keeps_a_given_conversation_id(fake_backend):
    event = {"path": "/v1/chat", "body": json.dumps(
        {"game_name": "Catan", "query": "q", "conversation_id": "conv_001"})}

    assert json.loads(handler.handler(event)["body"])["conversation_id"] == "conv_001"


def test_chat_route_rejects_a_missing_query():
    reply = handler.handler({"rawPath": "/v1/chat", "body": json.dumps({"game_name": "Catan"})})

    assert reply["statusCode"] == 400


def test_games_route_lists_games():
    reply = handler.handler({"rawPath": "/v1/games"})

    assert json.loads(reply["body"]) == {"games": ["Catan", "Ticket to Ride: Europe"]}


# --- model registry ---------------------------------------------------------

class FakeRegistry:
    """Stands in for the SageMaker client: packages in one group, in memory."""

    def __init__(self):
        self.packages = []

    def create_model_package(self, **kwargs):
        arn = f"arn:aws:sagemaker:us-east-1:1:model-package/bga-rag/{len(self.packages) + 1}"
        self.packages.append({
            "ModelPackageArn": arn,
            "ModelPackageVersion": len(self.packages) + 1,
            "ModelApprovalStatus": kwargs["ModelApprovalStatus"],
            "CustomerMetadataProperties": dict(kwargs["CustomerMetadataProperties"]),
        })
        return {"ModelPackageArn": arn}

    def list_model_packages(self, ModelApprovalStatus=None, **kwargs):
        newest_first = reversed(self.packages)
        return {"ModelPackageSummaryList": [
            p for p in newest_first
            if ModelApprovalStatus in (None, p["ModelApprovalStatus"])
        ]}

    def describe_model_package(self, ModelPackageName):
        return next(p for p in self.packages if p["ModelPackageArn"] == ModelPackageName)

    def update_model_package(
        self, ModelPackageArn, CustomerMetadataProperties=None, ModelApprovalStatus=None
    ):
        package = self.describe_model_package(ModelPackageArn)
        package["CustomerMetadataProperties"].update(CustomerMetadataProperties or {})
        if ModelApprovalStatus:
            package["ModelApprovalStatus"] = ModelApprovalStatus


def test_a_registered_version_loads_back_with_typed_settings_and_awaits_approval():
    client = FakeRegistry()

    number = registry.register({"top_k": 8, "temperature": 0.2}, client=client)

    assert number == 1
    assert client.packages[0]["ModelApprovalStatus"] == "PendingManualApproval"
    assert registry.load(1, client) == {"version": 1, "top_k": 8, "temperature": 0.2}


def test_approved_means_the_newest_approved_version():
    client = FakeRegistry()
    for top_k in (3, 4, 5):
        registry.register({"top_k": top_k}, client=client)
    client.packages[0]["ModelApprovalStatus"] = "Approved"
    client.packages[1]["ModelApprovalStatus"] = "Approved"

    assert registry.load("approved", client) == {"version": 2, "top_k": 4}


def test_a_missing_version_or_unknown_setting_is_an_error():
    client = FakeRegistry()
    with pytest.raises(LookupError, match="approved"):
        registry.load("approved", client)
    with pytest.raises(ValueError, match="top_p"):
        registry.register({"top_p": 1}, client=client)


def test_recorded_metrics_do_not_disturb_the_settings():
    client = FakeRegistry()
    registry.register({"top_k": 8}, client=client)

    registry.record(1, {"eval_pass_rate": 0.9}, client)

    assert client.packages[0]["CustomerMetadataProperties"] == {"top_k": "8", "eval_pass_rate": "0.9"}
    assert registry.load(1, client) == {"version": 1, "top_k": 8}


def test_rejected_candidate_changes_only_its_lifecycle_status():
    client = FakeRegistry()
    registry.register({"top_k": 8}, client=client)

    registry.set_approval(1, "Rejected", client)

    assert client.packages[0]["ModelApprovalStatus"] == "Rejected"
    assert registry.load(1, client)["top_k"] == 8


def test_request_router_samples_candidate_without_conversation_stickiness(monkeypatch):
    client = FakeRegistry()
    registry.register({"top_k": 4}, client=client)
    registry.register({"top_k": 9}, client=client)
    provider = type("Provider", (), {"get": lambda self: {
        "stable_version": 1, "candidate_version": 2, "candidate_percent": 10,
    }})()

    stable = routing.SettingsRouter(provider, client, chooser=lambda: 50).select()
    candidate = routing.SettingsRouter(provider, client, chooser=lambda: 5).select()

    assert stable.version == 1 and stable.top_k == 4
    assert candidate.version == 2 and candidate.top_k == 9
    assert stable.routing_role == "stable"
    assert candidate.routing_role == "candidate"


def test_candidate_telemetry_emits_failure_and_latency_dimensions(monkeypatch):
    class FakeCloudWatch:
        request = None

        def put_metric_data(self, **request):
            self.request = request

    client = FakeCloudWatch()
    monkeypatch.setenv("ARBITER_ENVIRONMENT", "prod")
    candidate = ModelSettings(version=7, routing_role="candidate")

    telemetry.publish_candidate(candidate, {
        "outcome": "error", "error_kind": "configuration", "total_ms": 1200,
    }, client)

    names = {metric["MetricName"] for metric in client.request["MetricData"]}
    assert names == {"Requests", "TotalLatency", "ApplicationErrors", "ConfigurationErrors"}
    assert client.request["Namespace"] == "BGA/Model"
    assert client.request["MetricData"][0]["Dimensions"] == [
        {"Name": "Environment", "Value": "prod"},
        {"Name": "Role", "Value": "candidate"},
    ]


def test_stable_requests_do_not_publish_candidate_metrics():
    class FailIfCalled:
        def put_metric_data(self, **request):
            raise AssertionError("stable traffic must not publish candidate metrics")

    telemetry.publish_candidate(ModelSettings(version=6, routing_role="stable"), {}, FailIfCalled())


def test_managed_prompt_uses_registered_arn_and_variables():
    client = FakeConverse([{"toolUse": {"input": {"answer": "No.", "used_passages": [1]}}}])
    settings = ModelSettings(version=3, prompt_arn=(
        "arn:aws:bedrock:us-east-1:123456789012:prompt/ABCDEFGHIJ:3"
    ))

    generate.generate("Catan", "Can I win?", [FAQ], settings=settings, client=client)

    assert client.request["modelId"] == settings.prompt_arn
    assert client.request["promptVariables"]["game_name"] == {"text": "Catan"}
    assert FAQ["text"] in client.request["promptVariables"]["passages"]["text"]
    assert "system" not in client.request and "toolConfig" not in client.request


@pytest.fixture
def version_in_use():
    """A registry holding version 1, loaded as immutable request settings."""
    client = FakeRegistry()
    registry.register({"answer_model_id": "other-model", "prompt_version": "v2",
                       "temperature": 0.5, "max_tokens": 300}, client=client)
    return ModelSettings.from_registry(registry.load(1, client))


def test_a_version_in_use_sets_the_model_the_prompt_and_the_sampling(version_in_use):
    client = FakeConverse([{"toolUse": {"input": {"answer": "No.", "used_passages": [1]}}}])

    generate.generate("Catan", "q", [FAQ], settings=version_in_use, client=client)

    assert client.request["modelId"] == "other-model"
    assert "Catan" in client.request["system"][0]["text"]
    assert client.request["inferenceConfig"] == {"maxTokens": 300, "temperature": 0.5}
    assert config.TOP_K == 5  # a version leaves alone what it does not set


def test_the_log_line_names_the_version_in_use(version_in_use, fake_backend, caplog):
    answer.answer_question("Catan", "q", settings=version_in_use)

    assert logged(caplog)[0]["model_version"] == 1
    assert logged(caplog)[0]["model_id"] == "other-model"


def test_answer_metric_line_reports_each_number_with_its_unit():
    line = telemetry.answer_metric_line({
        "outcome": "answered", "total_ms": 4631, "retrieve_ms": 3247, "generate_ms": 1384,
        "distances": [0.79, 0.80], "input_tokens": 1942, "output_tokens": 161,
        "question": "How do I win",
    }, "dev")

    directive = line["_aws"]["CloudWatchMetrics"][0]
    assert directive["Namespace"] == "BGA/Answers"
    assert directive["Dimensions"] == [["Environment"]]
    assert {m["Name"]: m["Unit"] for m in directive["Metrics"]} == {
        "TotalLatency": "Milliseconds", "SearchLatency": "Milliseconds",
        "ModelLatency": "Milliseconds", "ClosestDistance": "None",
        "InputTokens": "Count", "OutputTokens": "Count",
    }
    assert line["Environment"] == "dev"
    assert line["ClosestDistance"] == 0.79
    assert line["TotalLatency"] == 4631
    assert "question" not in line


def test_answer_metric_line_skips_missing_numbers():
    line = telemetry.answer_metric_line({"outcome": "unknown_game", "total_ms": 3}, "prod")
    assert [m["Name"] for m in line["_aws"]["CloudWatchMetrics"][0]["Metrics"]] == ["TotalLatency"]
    assert telemetry.answer_metric_line({"outcome": "error"}, "prod") is None


def test_answer_metric_line_is_printed_only_in_lambda(monkeypatch, capsys):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    telemetry.publish_answer({"total_ms": 5})
    assert capsys.readouterr().out == ""

    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "bga-dev-api-chat")
    monkeypatch.setenv("ARBITER_ENVIRONMENT", "dev")
    telemetry.publish_answer({"total_ms": 5})
    printed = json.loads(capsys.readouterr().out)
    assert printed["TotalLatency"] == 5
    assert printed["Environment"] == "dev"
