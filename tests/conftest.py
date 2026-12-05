# Version: 2026-12-05 - Globala testfixturer med automatisk kontroll av utfasningsvarningar i caplog
"""Gemensamma pytest-fixturer för integrationstester av varmegolv_kontroll."""

import logging
from collections.abc import Generator
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util

pytest_plugins = "pytest_homeassistant_custom_component"

# Strängar som avslöjar utfasningsvarningar från Home Assistant kopplade till komponenten
DEPRECATION_MARKERS: tuple[str, ...] = (
    "Detected that custom integration",
    "deprecated",
    "_attr_temperature_unit",
    "current_temperature",
    "target_temperature",
)


@pytest.fixture(autouse=True)
def restore_timezone() -> Generator[None]:
    """Återställer standardtidszonen efter varje test för att undvika tillståndsläckage."""
    default_tz = dt_util.DEFAULT_TIME_ZONE
    yield
    dt_util.DEFAULT_TIME_ZONE = default_tz


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Aktiverar laddning av custom integrations under custom_components/."""
    yield


@pytest.fixture(autouse=True)
def skip_notifications() -> Generator[None]:
    """Förhindrar skapande av persistent_notification under enhetstester."""
    with (
        patch("homeassistant.components.persistent_notification.async_create"),
        patch("homeassistant.components.persistent_notification.async_dismiss"),
    ):
        yield


@pytest.fixture(autouse=True)
def fail_on_component_deprecations(
    caplog: pytest.LogCaptureFixture,
) -> Generator[None]:
    """Fäller testet om Home Assistant loggat utfasningsvarningar för varmegolv_kontroll."""
    yield
    deprecation_records = [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and (
            "varmegolv_kontroll" in record.getMessage()
            or record.name.startswith("homeassistant.helpers.frame")
            or record.name.startswith("homeassistant.helpers.deprecation")
        )
        and any(marker in record.getMessage() for marker in DEPRECATION_MARKERS)
    ]
    assert not deprecation_records, (
        f"Utfasningsvarningar upptäcktes i loggen: {deprecation_records}"
    )
