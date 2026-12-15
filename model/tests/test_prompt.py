import hashlib
import json

from botocore.exceptions import ClientError
import pytest

from dev import prompt


class FakePrompts:
    def __init__(self, versions=(), create_error=None):
        self.prompt = {"id": "PROMPT1234", "name": "bga-rag", "version": "DRAFT"}
        self.versions = list(versions)
        self.create_error = create_error
        self.created = 0
        self.deleted = []
        self.updated = 0

    def list_prompts(self, promptIdentifier=None, **_request):
        return {"promptSummaries": self.versions if promptIdentifier else [self.prompt]}

    def update_prompt(self, **_request):
        self.updated += 1

    def create_prompt_version(self, **request):
        self.created += 1
        if self.create_error is not None:
            error, self.create_error = self.create_error, None
            raise error
        version = str(max([int(item["version"]) for item in self.versions] or [0]) + 1)
        return {"arn": f"arn:aws:bedrock:us-east-1:123456789012:prompt/PROMPT1234:{version}"}

    def delete_prompt(self, **request):
        self.deleted.append(request)


def version(number, description):
    return {
        "version": str(number),
        "description": description,
        "arn": f"arn:aws:bedrock:us-east-1:123456789012:prompt/PROMPT1234:{number}",
    }


def client_error(code, message=None):
    return ClientError(
        {"Error": {"Code": code, "Message": message or code}},
        "CreatePromptVersion",
    )


def test_publish_reuses_the_version_with_the_same_prompt_hash():
    expected_hash = hashlib.sha256(
        json.dumps(
            prompt.prompt_variant(), sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    client = FakePrompts([version(4, f"sha256:{expected_hash}")])

    result = prompt.publish(client=client)

    assert result == {"prompt_arn": client.versions[0]["arn"], "prompt_sha256": expected_hash}
    assert client.updated == 0
    assert client.created == 0


def test_publish_deletes_oldest_version_and_retries_when_prompt_is_full():
    client = FakePrompts(
        [version(7, "old-seven"), version(3, "old-three")],
        create_error=client_error("ServiceQuotaExceededException"),
    )

    prompt.publish(client=client)

    assert client.created == 2
    assert client.deleted == [{"promptIdentifier": "PROMPT1234", "promptVersion": "3"}]


def test_publish_handles_bedrocks_validation_exception_for_the_version_limit():
    client = FakePrompts(
        [version(2, "old-two"), version(1, "old-one")],
        create_error=client_error(
            "ValidationException",
            "The maximum number of versions for this prompt has been reached.",
        ),
    )

    prompt.publish(client=client)

    assert client.created == 2
    assert client.deleted == [{"promptIdentifier": "PROMPT1234", "promptVersion": "1"}]


def test_publish_handles_bedrocks_named_prompt_version_quota():
    client = FakePrompts(
        [version(4, "old-four"), version(6, "old-six")],
        create_error=client_error(
            "ValidationException",
            "max-number-versions-per-prompt is 10",
        ),
    )

    prompt.publish(client=client)

    assert client.created == 2
    assert client.deleted == [{"promptIdentifier": "PROMPT1234", "promptVersion": "4"}]


def test_publish_treats_any_validation_message_containing_max_as_the_quota():
    client = FakePrompts(
        [version(9, "old-nine"), version(5, "old-five")],
        create_error=client_error("ValidationException", "max"),
    )

    prompt.publish(client=client)

    assert client.created == 2
    assert client.deleted == [{"promptIdentifier": "PROMPT1234", "promptVersion": "5"}]


def test_publish_does_not_delete_a_version_for_an_unrelated_error():
    client = FakePrompts(
        [version(1, "old-one")],
        create_error=client_error("AccessDeniedException"),
    )

    with pytest.raises(ClientError):
        prompt.publish(client=client)

    assert client.deleted == []


def test_publish_does_not_delete_for_an_unrelated_validation_exception():
    client = FakePrompts(
        [version(1, "old-one")],
        create_error=client_error("ValidationException", "The model ID is invalid."),
    )

    with pytest.raises(ClientError):
        prompt.publish(client=client)

    assert client.deleted == []
