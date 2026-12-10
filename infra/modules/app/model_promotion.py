"""Run the two-hour candidate canary, promotion, and immediate rollback."""

import json
import os

import boto3

NAMESPACE = "BGA/Model"


def _current():
    client = boto3.client("appconfigdata")
    session = client.start_configuration_session(
        ApplicationIdentifier=os.environ["APPLICATION_ID"],
        EnvironmentIdentifier=os.environ["ENVIRONMENT_ID"],
        ConfigurationProfileIdentifier=os.environ["PROFILE_ID"],
    )
    response = client.get_latest_configuration(
        ConfigurationToken=session["InitialConfigurationToken"]
    )
    return json.loads(response["Configuration"].read() or b"{}")


def _deploy(routing, description):
    client = boto3.client("appconfig")
    hosted = client.create_hosted_configuration_version(
        ApplicationId=os.environ["APPLICATION_ID"],
        ConfigurationProfileId=os.environ["PROFILE_ID"],
        Content=json.dumps(routing, separators=(",", ":")).encode(),
        ContentType="application/json",
        Description=description,
    )
    client.start_deployment(
        ApplicationId=os.environ["APPLICATION_ID"],
        EnvironmentId=os.environ["ENVIRONMENT_ID"],
        ConfigurationProfileId=os.environ["PROFILE_ID"],
        ConfigurationVersion=str(hosted["VersionNumber"]),
        DeploymentStrategyId=os.environ["STRATEGY_ID"],
        Description=description,
    )


def _dimensions(version):
    return [
        {"Name": "Environment", "Value": os.environ["BGA_ENVIRONMENT"]},
        {"Name": "ModelVersion", "Value": str(version)},
    ]


def _alarm_names():
    prefix = f"bga-{os.environ['BGA_ENVIRONMENT']}-candidate-"
    return {
        "error_rate": prefix + "error-rate",
        "errors": prefix + "errors",
        "latency": prefix + "latency",
        "dependency": prefix + "dependency-errors",
        "configuration": prefix + "configuration-errors",
    }


def _put_alarms(version):
    client = boto3.client("cloudwatch")
    dimensions = _dimensions(version)
    names = _alarm_names()
    metric = lambda name: {
        "Namespace": NAMESPACE, "MetricName": name, "Dimensions": dimensions,
    }
    client.put_metric_alarm(
        AlarmName=names["error_rate"],
        AlarmDescription="Candidate application error rate is at least 5% for ten minutes.",
        Metrics=[
            {"Id": "errors", "MetricStat": {
                "Metric": metric("ApplicationErrors"), "Period": 300, "Stat": "Sum",
            }, "ReturnData": False},
            {"Id": "requests", "MetricStat": {
                "Metric": metric("Requests"), "Period": 300, "Stat": "Sum",
            }, "ReturnData": False},
            {"Id": "rate", "Expression": "IF(requests>0,100*errors/requests,0)",
             "Label": "Candidate error rate", "ReturnData": True},
        ],
        EvaluationPeriods=2,
        DatapointsToAlarm=2,
        Threshold=5,
        ComparisonOperator="GreaterThanOrEqualToThreshold",
        TreatMissingData="notBreaching",
    )

    definitions = [
        (names["errors"], "ApplicationErrors", "Sum", 3, 1,
         "At least three candidate application errors in five minutes."),
        (names["latency"], "TotalLatency", "p95", 25000, 3,
         "Candidate p95 latency is at least 25 seconds for fifteen minutes."),
        (names["dependency"], "DependencyErrors", "Sum", 2, 1,
         "At least two candidate dependency errors in five minutes."),
        (names["configuration"], "ConfigurationErrors", "Sum", 1, 1,
         "Any candidate prompt-loading or configuration error."),
    ]
    for name, metric_name, statistic, threshold, periods, description in definitions:
        request = {
            "AlarmName": name,
            "AlarmDescription": description,
            "Namespace": NAMESPACE,
            "MetricName": metric_name,
            "Dimensions": dimensions,
            "Period": 300,
            "EvaluationPeriods": periods,
            "DatapointsToAlarm": periods,
            "Threshold": threshold,
            "ComparisonOperator": "GreaterThanOrEqualToThreshold",
            "TreatMissingData": "notBreaching",
        }
        if statistic.startswith("p"):
            request["ExtendedStatistic"] = statistic
        else:
            request["Statistic"] = statistic
        client.put_metric_alarm(**request)


def _delete_alarms():
    boto3.client("cloudwatch").delete_alarms(AlarmNames=list(_alarm_names().values()))


def _introduce(event):
    detail = (event.get("event") or {}).get("detail") or {}
    if detail.get("ModelPackageGroupName") != os.environ["MODEL_GROUP"]:
        raise ValueError("Unexpected model package group")
    if detail.get("ModelApprovalStatus") != "Approved":
        raise ValueError("Model package is not approved")
    version = int(detail["ModelPackageVersion"])
    package = boto3.client("sagemaker").describe_model_package(
        ModelPackageName=detail["ModelPackageArn"]
    )
    if package["ModelApprovalStatus"] != "Approved":
        raise ValueError("Model package approval changed")
    metadata = package.get("CustomerMetadataProperties") or {}
    if not metadata.get("prompt_arn"):
        raise ValueError("Approved model package has no immutable prompt_arn")

    routing = _current()
    if routing.get("stable_version") == version:
        return {"candidate_version": version, "unchanged": True}
    routing.update(candidate_version=version, candidate_percent=int(os.environ["CANARY_PERCENT"]))
    _put_alarms(version)
    _deploy(routing, f"Registry version {version} at {os.environ['CANARY_PERCENT']}%")
    return {"candidate_version": version}


def _rollback(version=None):
    routing = _current()
    current = routing.get("candidate_version")
    if current is None or (version is not None and int(version) != int(current)):
        return {"unchanged": True, **routing}
    routing.update(candidate_version=None, candidate_percent=0)
    _deploy(routing, f"Automatic rollback of registry version {current}")
    _delete_alarms()
    return {"rolled_back": current, **routing}


def _complete(version):
    routing = _current()
    if routing.get("candidate_version") != int(version):
        return {"unchanged": True, **routing}
    alarms = boto3.client("cloudwatch").describe_alarms(
        AlarmNames=list(_alarm_names().values())
    ).get("MetricAlarms", [])
    if any(alarm.get("StateValue") == "ALARM" for alarm in alarms):
        return _rollback(version)
    routing.update(stable_version=int(version), candidate_version=None, candidate_percent=0)
    _deploy(routing, f"Automatic promotion of registry version {version} after two hours")
    _delete_alarms()
    return {"promoted": int(version), **routing}


def handler(event, context):
    action = event.get("action")
    if action == "introduce":
        return _introduce(event)
    if action == "complete":
        return _complete(event["version"])
    if action == "rollback":
        return _rollback(event.get("version"))
    raise ValueError(f"Unknown canary action: {action}")
