"""Metrics for monitoring: one metric line per answer, and candidate metrics for
the automated two-hour canary controller."""

import json
import logging
import os
import time

from . import config

logger = logging.getLogger(__name__)

NAMESPACE = "BGA/Model"
ANSWERS_NAMESPACE = "BGA/Answers"

# Log field -> (metric name, unit) for the per-answer metric line.
ANSWER_METRICS = {
    "total_ms": ("TotalLatency", "Milliseconds"),
    "retrieve_ms": ("SearchLatency", "Milliseconds"),
    "generate_ms": ("ModelLatency", "Milliseconds"),
    "closest_distance": ("ClosestDistance", "None"),
    "input_tokens": ("InputTokens", "Count"),
    "output_tokens": ("OutputTokens", "Count"),
}


def answer_metric_line(log, environment):
    """Build the per-answer metric line in CloudWatch's Embedded Metric Format.

    CloudWatch turns each number in the line into a metric with an Environment
    dimension. Returns None when the answer has no numbers to report.
    """
    values = dict(log)
    distances = log.get("distances") or []
    if distances and distances[0] is not None:
        values["closest_distance"] = distances[0]
    present = {
        field: spec for field, spec in ANSWER_METRICS.items()
        if isinstance(values.get(field), (int, float)) and not isinstance(values.get(field), bool)
    }
    if not present:
        return None
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": ANSWERS_NAMESPACE,
                "Dimensions": [["Environment"]],
                "Metrics": [{"Name": name, "Unit": unit} for name, unit in present.values()],
            }],
        },
        "Environment": environment,
    }
    line.update({name: values[field] for field, (name, _unit) in present.items()})
    return line


def publish_answer(log):
    """Print the per-answer metric line. Only Lambda's log reads it, so it is
    skipped elsewhere, such as dev.ask on a laptop."""
    if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return
    try:
        line = answer_metric_line(log, os.environ.get("ARBITER_ENVIRONMENT", "local"))
        if line:
            print(json.dumps(line), flush=True)
    except Exception as error:
        logger.warning("Answer metric line failed: %s", type(error).__name__)


def publish_candidate(settings, log, client=None):
    """Publish one candidate request; telemetry failure never fails the request."""
    if settings.routing_role != "candidate" or settings.version is None:
        return
    try:
        if client is None:
            import boto3
            client = boto3.client("cloudwatch", region_name=config.REGION)
        # Labelled by role rather than version number, so the canary alarms in
        # infra/modules/app/monitoring.tf can watch them without knowing the version.
        # The version is still in the answer's log line.
        dimensions = [
            {"Name": "Environment", "Value": os.environ.get("ARBITER_ENVIRONMENT", "local")},
            {"Name": "Role", "Value": "candidate"},
        ]
        metrics = [{"MetricName": "Requests", "Value": 1, "Unit": "Count", "Dimensions": dimensions}]
        if log.get("total_ms") is not None:
            metrics.append({
                "MetricName": "TotalLatency",
                "Value": log["total_ms"],
                "Unit": "Milliseconds",
                "Dimensions": dimensions,
            })
        if log.get("outcome") == "error":
            metrics.append({
                "MetricName": "ApplicationErrors", "Value": 1,
                "Unit": "Count", "Dimensions": dimensions,
            })
            kind = "ConfigurationErrors" if log.get("error_kind") == "configuration" else "DependencyErrors"
            metrics.append({
                "MetricName": kind, "Value": 1,
                "Unit": "Count", "Dimensions": dimensions,
            })
        client.put_metric_data(Namespace=NAMESPACE, MetricData=metrics)
    except Exception as error:
        logger.warning("Candidate metric publication failed: %s", type(error).__name__)
