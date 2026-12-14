"""Select and cache stable/candidate registry settings for each request."""

import json
import logging
import os
import random
import threading
import time

from . import config, registry
from .settings import ModelSettings

logger = logging.getLogger(__name__)


class AppConfigRoutingProvider:
    """Poll AppConfig Data and retain the last valid routing document."""

    def __init__(self, client=None, poll_seconds=None):
        self.client = client
        self.poll_seconds = int(poll_seconds or os.environ.get("ARBITER_CONFIG_POLL_SECONDS", "45"))
        self._token = None
        self._value = None
        self._checked_at = 0.0

    def _configured(self):
        return all(os.environ.get(name) for name in (
            "ARBITER_APPCONFIG_APPLICATION",
            "ARBITER_APPCONFIG_ENVIRONMENT",
            "ARBITER_APPCONFIG_PROFILE",
        ))

    def get(self):
        if not self._configured():
            return None
        now = time.monotonic()
        if self._value is not None and now - self._checked_at < self.poll_seconds:
            return self._value
        try:
            if self.client is None:
                import boto3
                self.client = boto3.client("appconfigdata", region_name=config.REGION)
            if self._token is None:
                response = self.client.start_configuration_session(
                    ApplicationIdentifier=os.environ["ARBITER_APPCONFIG_APPLICATION"],
                    EnvironmentIdentifier=os.environ["ARBITER_APPCONFIG_ENVIRONMENT"],
                    ConfigurationProfileIdentifier=os.environ["ARBITER_APPCONFIG_PROFILE"],
                    RequiredMinimumPollIntervalInSeconds=max(15, self.poll_seconds),
                )
                self._token = response["InitialConfigurationToken"]
            response = self.client.get_latest_configuration(ConfigurationToken=self._token)
            self._token = response["NextPollConfigurationToken"]
            payload = response["Configuration"].read()
            if payload:
                self._value = validate_routing(json.loads(payload))
            self._checked_at = now
        except Exception as error:
            logger.warning("Keeping last model routing configuration: %s", type(error).__name__)
        return self._value


def validate_routing(value):
    if not isinstance(value, dict):
        raise ValueError("Model routing configuration must be a JSON object")
    stable = value.get("stable_version")
    candidate = value.get("candidate_version")
    percent = value.get("candidate_percent", 0)
    for name, version in (("stable_version", stable), ("candidate_version", candidate)):
        if version is not None and (not isinstance(version, int) or version < 1):
            raise ValueError(f"{name} must be null or a positive integer")
    if not isinstance(percent, (int, float)) or not 0 <= percent <= 100:
        raise ValueError("candidate_percent must be between 0 and 100")
    if candidate is None and percent != 0:
        raise ValueError("candidate_percent must be 0 without a candidate_version")
    return {"stable_version": stable, "candidate_version": candidate, "candidate_percent": percent}


class SettingsRouter:
    def __init__(self, provider=None, registry_client=None, chooser=None):
        self.provider = provider or AppConfigRoutingProvider()
        self.registry_client = registry_client
        self.chooser = chooser or (lambda: random.random() * 100)
        self._cache = {}
        self._lock = threading.Lock()

    def _load(self, version):
        if version is None:
            return ModelSettings.defaults()
        version = int(version)
        with self._lock:
            if version not in self._cache:
                self._cache[version] = ModelSettings.from_registry(
                    registry.load(version, self.registry_client)
                )
            return self._cache[version]

    def select(self):
        fixed = os.environ.get("ARBITER_MODEL_VERSION")
        if fixed:
            return self._load(fixed).as_routing_role("override")
        route = self.provider.get()
        if not route:
            return ModelSettings.defaults()
        candidate = route["candidate_version"]
        if candidate is not None and self.chooser() < route["candidate_percent"]:
            return self._load(candidate).as_routing_role("candidate")
        return self._load(route["stable_version"]).as_routing_role("stable")


_router = SettingsRouter()


def select_settings():
    return _router.select()
