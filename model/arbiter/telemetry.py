"""Candidate metrics used by the automated two-hour canary controller."""

import logging
import os

from . import config

logger = logging.getLogger(__name__)

NAMESPACE = "BGA/Model"


def publish_candidate(settings, log, client=None):
    """Publish one candidate request; telemetry failure never fails the request."""
    if settings.routing_role != "candidate" or settings.version is None:
        return
    try:
        if client is None:
            import boto3
            client = boto3.client("cloudwatch", region_name=config.REGION)
        dimensions = [
            {"Name": "Environment", "Value": os.environ.get("ARBITER_ENVIRONMENT", "local")},
            {"Name": "ModelVersion", "Value": str(settings.version)},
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
