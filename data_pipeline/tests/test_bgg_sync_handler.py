"""Local unit coverage for the scheduled BGG metadata adapter."""

from io import BytesIO
import json
import xml.etree.ElementTree as ET

from lambda_handlers import bgg_sync_handler as sync


def _item():
    return ET.fromstring(
        """<items><item id="13" type="boardgame">
        <name type="primary" value="CATAN" />
        <description>Build roads &amp; settlements.</description>
        <minplayers value="3" /><maxplayers value="4" />
        <playingtime value="90" /><minage value="10" />
        <link type="boardgamecategory" value="Negotiation" />
        </item></items>"""
    )


class _S3:
    exceptions = type("Exceptions", (), {})()

    def __init__(self, state):
        self.state = state
        self.puts = []

    def get_object(self, **kwargs):
        key = kwargs["Key"]
        state = self.state.get(key, self.state) if key not in self.state else self.state[key]
        return {"Body": BytesIO(json.dumps(state).encode())}

    def put_object(self, **kwargs):
        self.puts.append(kwargs)


class _Secrets:
    def get_secret_value(self, **kwargs):
        assert kwargs["SecretId"] == "secret-arn"
        return {"SecretString": "test-token"}


class _StepFunctions:
    def __init__(self, status="FAILED"):
        self.status = status
        self.started = []

    def describe_execution(self, **kwargs):
        return {"status": self.status}

    def start_execution(self, **kwargs):
        self.started.append(kwargs)
        return {"executionArn": "execution-arn"}


def _configure(monkeypatch, state, status="FAILED"):
    s3, sfn = _S3(state), _StepFunctions(status)
    monkeypatch.setattr(sync, "s3", s3)
    monkeypatch.setattr(sync, "sfn", sfn)
    monkeypatch.setattr(sync, "secrets", _Secrets())
    monkeypatch.setattr(sync, "_fetch_xml", lambda bgg_id, token: _item())
    monkeypatch.setattr(sync.time, "sleep", lambda _: None)
    monkeypatch.setenv("BGA_BUCKET", "bucket")
    monkeypatch.setenv("BGA_INGESTION_STATE_MACHINE_ARN", "state-machine-arn")
    monkeypatch.setenv("BGA_BGG_TOKEN_SECRET_ARN", "secret-arn")
    return s3, sfn


def test_changed_metadata_is_staged_and_retried_with_a_fresh_execution_name(monkeypatch):
    s3, sfn = _configure(monkeypatch, {"sha256": "old", "execution_arn": "old-execution"})

    result = sync.lambda_handler({}, None)

    assert result["results"][0] == {"game_id": "catan", "status": "submitted"}
    assert len(sfn.started) == 2
    assert sfn.started[0]["name"].startswith("bgg-game-13-")
    assert sfn.started[0]["name"] != sfn.started[1]["name"]
    assert len(s3.puts) == 4  # raw HTML and state for each configured game
    event = json.loads(sfn.started[0]["input"])
    assert event["metadata"]["authority"] == "unofficial"
    assert event["metadata"]["source_url"].endswith("/13")


def test_successful_unchanged_metadata_is_skipped(monkeypatch):
    import hashlib
    state = {}
    for game in sync.GAMES:
        rendered = sync._render(_item().find("item"), game)
        digest = hashlib.sha256(rendered.encode()).hexdigest()
        state[f"bgg-state/{game['bgg_id']}.json"] = {"sha256": digest, "execution_arn": "done"}
    s3, sfn = _configure(monkeypatch, state, status="SUCCEEDED")

    result = sync.lambda_handler({}, None)

    assert result["results"][0]["status"] == "unchanged"
    assert sfn.started == []
    assert s3.puts == []


class _SecretWithoutValue:
    def get_secret_value(self, **kwargs):
        error = Exception("no AWSCURRENT version")
        error.response = {"Error": {"Code": "ResourceNotFoundException"}}
        raise error


def test_sync_is_skipped_until_a_token_is_stored(monkeypatch):
    s3, sfn = _configure(monkeypatch, {})
    monkeypatch.setattr(sync, "secrets", _SecretWithoutValue())

    result = sync.lambda_handler({}, None)

    assert result == {"results": [], "skipped": "no_token"}
    assert sfn.started == []
    assert s3.puts == []
