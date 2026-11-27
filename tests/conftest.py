"""Fixtures."""

from unittest.mock import AsyncMock, patch

import pytest

# Import our custom_components package first, so the loader finds it instead of the harness's testing_config one.
import custom_components  # noqa: F401  pylint: disable=unused-import

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def no_configuration_yaml():
    """MQTT reads configuration.yaml on setup; the test harness ships none."""
    with patch("homeassistant.config.async_hass_config_yaml", AsyncMock(return_value={})):
        yield


@pytest.fixture(autouse=True)
def no_migration_waits():
    """The one-time discovery migration waits for the broker and the other side; the tests drive both directly."""
    with (
        patch("custom_components.mqtt_mirror.mirror.RETAINED_WAIT", 0),
        patch("custom_components.mqtt_mirror.mirror.MIGRATION_PAUSE", 0),
    ):
        yield


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The MQTT client schedules a periodic housekeeping timer that outlives each test."""
    return True
