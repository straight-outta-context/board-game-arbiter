"""Publish the source prompt as an immutable Bedrock Prompt Management version."""

import argparse
import hashlib
import json

import boto3
from botocore.exceptions import ClientError

from arbiter import config


def _list_prompts(client, **request):
    summaries = []
    while True:
        response = client.list_prompts(maxResults=1000, **request)
        summaries.extend(response.get("promptSummaries", []))
        token = response.get("nextToken")
        if not token:
            return summaries
        request["nextToken"] = token


def _create_version(client, prompt_id, prompt_hash, versions):
    request = {
        "promptIdentifier": prompt_id,
        "description": f"sha256:{prompt_hash}",
    }
    quota_error = None
    try:
        return client.create_prompt_version(**request)
    except ClientError as error:
        details = error.response.get("Error", {})
        code = details.get("Code")
        message = details.get("Message", "").lower()
        version_limit_validation = (
            code == "ValidationException"
            and "max" in message
        )
        if code != "ServiceQuotaExceededException" and not version_limit_validation:
            raise
        quota_error = error

    numbered_versions = [item for item in versions if item.get("version", "").isdigit()]
    if not numbered_versions:
        raise quota_error
    oldest = min(numbered_versions, key=lambda item: int(item["version"]))
    client.delete_prompt(promptIdentifier=prompt_id, promptVersion=oldest["version"])
    return client.create_prompt_version(**request)


def prompt_variant():
    return {
        "name": "default",
        "templateType": "CHAT",
        "templateConfiguration": {
            "chat": {
                "system": [{"text": f"{config.BASE_PROMPT}\n\n{{{{grounding_rules}}}}"}],
                "messages": [{
                    "role": "user",
                    "content": [{"text": "{{passages}}\n\nQuestion: {{question}}"}],
                }],
                "inputVariables": [
                    {"name": "game_name"},
                    {"name": "grounding_rules"},
                    {"name": "passages"},
                    {"name": "question"},
                ],
                "toolConfiguration": config.TOOL_CONFIG,
            }
        },
        "modelId": config.ANSWER_MODEL_ID,
        "inferenceConfiguration": {
            "text": {
                "maxTokens": config.MAX_TOKENS,
                "temperature": config.TEMPERATURE,
            }
        },
    }


def publish(name="bga-rag", description="Board Game Arbiter RAG prompt", client=None):
    client = client or boto3.client("bedrock-agent", region_name=config.REGION)
    variant = prompt_variant()
    prompt_hash = hashlib.sha256(
        json.dumps(variant, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    summaries = _list_prompts(client)
    existing = next((item for item in summaries if item["name"] == name), None)
    request = {
        "name": name,
        "description": description,
        "variants": [variant],
        "defaultVariant": "default",
    }
    if existing:
        versions = _list_prompts(client, promptIdentifier=existing["id"])
        matching = next((
            item for item in versions
            if item.get("description") == f"sha256:{prompt_hash}"
        ), None)
        if matching:
            return {"prompt_arn": matching["arn"], "prompt_sha256": prompt_hash}
        client.update_prompt(promptIdentifier=existing["id"], **request)
        prompt_id = existing["id"]
    else:
        prompt_id = client.create_prompt(**request)["id"]
        versions = []
    version = _create_version(client, prompt_id, prompt_hash, versions)
    return {"prompt_arn": version["arn"], "prompt_sha256": prompt_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="bga-rag")
    args = parser.parse_args()
    print(json.dumps(publish(args.name)))


if __name__ == "__main__":
    main()
