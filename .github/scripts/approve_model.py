"""Lists the model versions waiting for approval, and approves one when asked.

The Approve model workflow runs this. Without --version it only lists: every waiting
version with its evaluation results, the stable version to compare against, and any
version still in its canary. With --version it approves that version, but only if it
is waiting and no other version is in its canary.

Run from the repository root with model/ on the Python path:

    PYTHONPATH=model python .github/scripts/approve_model.py --environment dev
"""

import argparse
import json
import os
import sys

import boto3

from arbiter import registry

WAITING = "PendingManualApproval"


def routing(environment, region):
    """The live routing document: stable_version, candidate_version, candidate_percent."""
    client = boto3.client("appconfigdata", region_name=region)
    token = client.start_configuration_session(
        ApplicationIdentifier=f"bga-{environment}-model-routing",
        EnvironmentIdentifier=environment,
        ConfigurationProfileIdentifier="model-routing",
    )["InitialConfigurationToken"]
    payload = client.get_latest_configuration(ConfigurationToken=token)["Configuration"].read()
    return json.loads(payload)


def running_canaries(environment, region):
    """Names of canary workflow runs that have not finished yet."""
    client = boto3.client("stepfunctions", region_name=region)
    name = f"bga-{environment}-model-canary"
    machines = [m for m in client.list_state_machines()["stateMachines"] if m["name"] == name]
    if not machines:
        raise SystemExit(f"No state machine named {name}. Has this environment been deployed?")
    executions = client.list_executions(
        stateMachineArn=machines[0]["stateMachineArn"], statusFilter="RUNNING"
    )["executions"]
    return [execution["name"] for execution in executions]


def details(version, client):
    """A version's registry entry plus the evaluation results stored on it."""
    stored = client.describe_model_package(ModelPackageName=version["arn"])
    return {**version, **(stored.get("CustomerMetadataProperties") or {})}


def row(version):
    report = version.get("eval_report_uri")
    return "| {} | {} | {} | {} | {} | {} |".format(
        version["version"],
        version.get("eval_pass_rate", "?"),
        version.get("eval_passed", "?"),
        version.get("eval_latency_p95_ms", "?"),
        version.get("git_commit", "?")[:7],
        f"`{report}`" if report else "none",
    )


def summary(environment, waiting, stable, candidate, canaries):
    lines = [f"## Model versions in {environment}", ""]
    if stable:
        lines.append(
            f"Stable version: **{stable['version']}**, pass rate {stable.get('eval_pass_rate', '?')}, "
            f"p95 latency {stable.get('eval_latency_p95_ms', '?')} ms."
        )
    else:
        lines.append("Stable version: none yet, so the API uses the settings built into the code.")
    if candidate is not None or canaries:
        lines.append(
            f"In canary: **{candidate if candidate is not None else 'starting'}**. "
            "Wait for its two hours to finish before approving another version."
        )
    else:
        lines.append("In canary: none.")
    lines.append("")
    if waiting:
        lines += [
            "Waiting for approval, newest first:",
            "",
            "| Version | Pass rate | Passed | p95 latency (ms) | Commit | Report |",
            "| --- | --- | --- | --- | --- | --- |",
            *[row(version) for version in waiting],
        ]
    else:
        lines.append("No versions are waiting for approval.")
    lines += ["", "model/README.md, under Approve a version, says what to check before approving."]
    return "\n".join(lines)


def write_summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary_file:
            summary_file.write(text + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", required=True, choices=["dev", "prod"])
    parser.add_argument("--version", type=int, help="approve this version; leave out to only list")
    args = parser.parse_args()

    region = os.environ.get("AWS_REGION", "us-east-1")
    client = boto3.client("sagemaker", region_name=region)

    versions = registry.list_versions(client)
    route = routing(args.environment, region)
    canaries = running_canaries(args.environment, region)
    candidate = route.get("candidate_version")
    stable_number = route.get("stable_version")

    waiting = [details(v, client) for v in versions if v["status"] == WAITING]
    stable = next((details(v, client) for v in versions if v["version"] == stable_number), None)
    write_summary(summary(args.environment, waiting, stable, candidate, canaries))

    if args.version is None:
        return

    chosen = next((v for v in versions if v["version"] == args.version), None)
    if chosen is None:
        sys.exit(f"There is no version {args.version} in {args.environment}.")
    if chosen["status"] != WAITING:
        sys.exit(f"Version {args.version} is {chosen['status']}, not {WAITING}, so it cannot be approved.")
    if candidate is not None or canaries:
        sys.exit(f"Another version is still in its canary, so version {args.version} was not approved.")

    registry.set_approval(args.version, "Approved", client)
    write_summary(
        f"\n## Approved version {args.version}\n\n"
        f"It now goes to 10% of requests in {args.environment}, and becomes the stable version "
        "in two hours unless a canary alarm fires."
    )


if __name__ == "__main__":
    main()
