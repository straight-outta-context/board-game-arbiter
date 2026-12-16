"""Format retrieved evidence and invoke one immutable model configuration."""

from . import config
from .settings import ModelSettings

NO_RULING = config.NO_RULING
BASE_PROMPT = config.BASE_PROMPT.replace("{{game_name}}", "{game_name}")


def build_system_prompt(game_name, grounded):
    """Fallback used before the first managed prompt is registered."""
    prompt = BASE_PROMPT.format(game_name=game_name)
    return f"{prompt}\n\n{config.GROUNDED_RULES}" if grounded else prompt


def format_passages(passages):
    """Number the passages and label each with its authority and source."""
    blocks = []
    for number, chunk in enumerate(passages, start=1):
        meta = chunk["metadata"]
        blocks.append(
            f'<passage number="{number}" authority="{meta.get("authority")}" '
            f'source="{meta.get("source_title")}" section="{meta.get("section") or ""}">\n'
            f'{chunk["text"]}\n</passage>'
        )
    return "\n\n".join(blocks)


def build_messages(query, passages=None, history=None):
    """Earlier turns first, then the question with its passages (if any)."""
    messages = [
        {"role": turn["role"], "content": [{"text": turn["content"]}]}
        for turn in history or []
    ]
    text = f"Question: {query}"
    if passages is not None:
        text = f"{format_passages(passages)}\n\n{text}"
    messages.append({"role": "user", "content": [{"text": text}]})
    return messages


def generate(game_name, query, passages=None, history=None, settings=None, client=None):
    """Invoke a managed prompt, or the local fallback before migration."""
    settings = settings or ModelSettings.defaults()
    if client is None:
        import boto3
        client = boto3.client("bedrock-runtime", region_name=config.REGION)

    if settings.prompt_arn:
        request = {
            "modelId": settings.prompt_arn,
            "promptVariables": {
                "game_name": {"text": game_name},
                "grounding_rules": {
                    "text": (
                        config.GROUNDED_RULES
                        if passages is not None
                        else "Answer from your general knowledge."
                    )
                },
                "passages": {
                    "text": format_passages(passages or []) or "No reference passages supplied."
                },
                "question": {"text": query},
            },
        }
    else:
        request = {
            "modelId": settings.answer_model_id,
            "system": [{"text": build_system_prompt(game_name, passages is not None)}],
            "messages": build_messages(query, passages, history),
            "toolConfig": config.TOOL_CONFIG,
            "inferenceConfig": {
                "maxTokens": settings.max_tokens,
                "temperature": settings.temperature,
            },
        }

    response = client.converse(**request)
    reported = response.get("usage") or {}
    usage = {
        "input_tokens": reported.get("inputTokens"),
        "output_tokens": reported.get("outputTokens"),
    }
    stop_reason = response.get("stopReason")
    for block in response["output"]["message"]["content"]:
        if "toolUse" in block:
            ruling = block["toolUse"]["input"]
            return {
                "answer": ruling.get("answer") or NO_RULING,
                "used_passages": ruling.get("used_passages") or [],
                "passage_excerpts": ruling.get("passage_excerpts") or [],
                "usage": usage,
                "stop_reason": stop_reason,
            }
    return {"answer": NO_RULING, "used_passages": [], "passage_excerpts": [],
            "usage": usage, "stop_reason": stop_reason}
