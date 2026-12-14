"""Inspect, introduce, promote, or roll back AppConfig model routing."""

import argparse
import json
import os

import boto3

from arbiter import config
from arbiter.routing import AppConfigRoutingProvider, validate_routing


def current(client=None):
    return AppConfigRoutingProvider(client=client, poll_seconds=15).get()


def deploy(value, description, client=None):
    value = validate_routing(value)
    client = client or boto3.client("appconfig", region_name=config.REGION)
    hosted = client.create_hosted_configuration_version(
        ApplicationId=os.environ["ARBITER_APPCONFIG_APPLICATION"],
        ConfigurationProfileId=os.environ["ARBITER_APPCONFIG_PROFILE"],
        Content=json.dumps(value, separators=(",", ":")).encode(),
        ContentType="application/json",
        Description=description,
    )
    client.start_deployment(
        ApplicationId=os.environ["ARBITER_APPCONFIG_APPLICATION"],
        EnvironmentId=os.environ["ARBITER_APPCONFIG_ENVIRONMENT"],
        ConfigurationProfileId=os.environ["ARBITER_APPCONFIG_PROFILE"],
        ConfigurationVersion=str(hosted["VersionNumber"]),
        DeploymentStrategyId=os.environ["ARBITER_APPCONFIG_STRATEGY"],
        Description=description,
    )
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("show")
    candidate = commands.add_parser("candidate")
    candidate.add_argument("version", type=int)
    candidate.add_argument("--percent", type=int, default=10)
    commands.add_parser("promote")
    commands.add_parser("rollback")
    args = parser.parse_args()

    value = current()
    if args.command == "show":
        print(json.dumps(value, indent=2))
        return
    if args.command == "candidate":
        value.update(candidate_version=args.version, candidate_percent=args.percent)
        description = f"Registry version {args.version} at {args.percent}%"
    elif args.command == "promote":
        if value.get("candidate_version") is None:
            raise SystemExit("There is no candidate to promote")
        version = value["candidate_version"]
        value.update(stable_version=version, candidate_version=None, candidate_percent=0)
        description = f"Promote registry version {version}"
    else:
        version = value.get("candidate_version")
        value.update(candidate_version=None, candidate_percent=0)
        description = f"Roll back registry version {version}"
    print(json.dumps(deploy(value, description), indent=2))


if __name__ == "__main__":
    main()
