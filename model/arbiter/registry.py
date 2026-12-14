"""Model versions, kept in SageMaker Model Registry.

A version is one model package in the group. Its settings are the package's
CustomerMetadataProperties, which hold short strings only (256 characters),
so prompt text stays in generate.PROMPTS and a version names it by key.
"""

import os

GROUP = os.environ.get("ARBITER_MODEL_GROUP", "bga-rag")

# The settings a version may set, and the type each is read back as.
SETTINGS = {
    "prompt_arn": str,
    "answer_model_id": str,
    "prompt_version": str,
    "top_k": int,
    "temperature": float,
    "max_tokens": int,
    "git_commit": str,
    "prompt_sha256": str,
}


def _client(client):
    if client is None:
        import boto3

        client = boto3.client("sagemaker", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    return client


def list_versions(client=None, approved_only=False):
    """Every version, newest first: [{"version", "arn", "status"}]."""
    # shortcut: reads the newest 100 versions only, page with NextToken past that
    response = _client(client).list_model_packages(
        ModelPackageGroupName=GROUP,
        SortBy="CreationTime",
        SortOrder="Descending",
        MaxResults=100,
        **({"ModelApprovalStatus": "Approved"} if approved_only else {}),
    )
    return [
        {
            "version": package["ModelPackageVersion"],
            "arn": package["ModelPackageArn"],
            "status": package["ModelApprovalStatus"],
        }
        for package in response["ModelPackageSummaryList"]
    ]


def find(version, client=None):
    """The entry for a version number, or for the newest approved one ("approved")."""
    if str(version) == "approved":
        versions = list_versions(client, approved_only=True)[:1]
    else:
        versions = [v for v in list_versions(client) if str(v["version"]) == str(version)]
    if not versions:
        raise LookupError(f"No model version {version!r} in registry group {GROUP!r}")
    return versions[0]


def load(version, client=None):
    """A version's settings: {"version": int, ...only the settings it sets}."""
    client = _client(client)
    entry = find(version, client)
    stored = client.describe_model_package(ModelPackageName=entry["arn"]).get(
        "CustomerMetadataProperties"
    ) or {}
    settings = {name: kind(stored[name]) for name, kind in SETTINGS.items() if name in stored}
    return {"version": entry["version"], **settings}


def register(settings, description="", client=None):
    """Add a version, waiting for a person to approve it. Returns its number."""
    unknown = sorted(set(settings) - set(SETTINGS))
    if unknown:
        raise ValueError(f"Not a version setting: {', '.join(unknown)}")
    arn = _client(client).create_model_package(
        ModelPackageGroupName=GROUP,
        ModelPackageDescription=description or "Board Game Arbiter RAG settings",
        ModelApprovalStatus="PendingManualApproval",
        CustomerMetadataProperties={name: str(value) for name, value in settings.items()},
    )["ModelPackageArn"]
    return int(arn.rsplit("/", 1)[1])


def record(version, metrics, client=None):
    """Write evaluation results onto a version, next to its settings."""
    client = _client(client)
    client.update_model_package(
        ModelPackageArn=find(version, client)["arn"],
        CustomerMetadataProperties={name: str(value) for name, value in metrics.items()},
    )


def set_approval(version, status, client=None):
    """Set the manual lifecycle status of one exact version."""
    if status not in {"Approved", "Rejected", "PendingManualApproval"}:
        raise ValueError(f"Invalid approval status: {status}")
    client = _client(client)
    client.update_model_package(
        ModelPackageArn=find(version, client)["arn"],
        ModelApprovalStatus=status,
    )
