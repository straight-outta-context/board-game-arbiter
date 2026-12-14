"""Publish the source prompt as an immutable Bedrock Prompt Management version."""

import argparse
import hashlib
import json

import boto3

from arbiter import config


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
    summaries = client.list_prompts(maxResults=100).get("promptSummaries", [])
    existing = next((item for item in summaries if item["name"] == name), None)
    request = {
        "name": name,
        "description": description,
        "variants": [variant],
        "defaultVariant": "default",
    }
    if existing:
        client.update_prompt(promptIdentifier=existing["id"], **request)
        prompt_id = existing["id"]
    else:
        prompt_id = client.create_prompt(**request)["id"]
    version = client.create_prompt_version(
        promptIdentifier=prompt_id,
        description=f"sha256:{prompt_hash}",
    )
    return {"prompt_arn": version["arn"], "prompt_sha256": prompt_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="bga-rag")
    args = parser.parse_args()
    print(json.dumps(publish(args.name)))


if __name__ == "__main__":
    main()
