# Version: 2026-12-05 - Tillagt Final-typning och svensk moduldokumentation
"""Konstanter för integrationen Golvvärmekontroll (varmegolv_kontroll)."""

from typing import Final

DOMAIN: Final[str] = "varmegolv_kontroll"

# Konfigurationsnycklar i data och options
CONF_TEMP_SENSOR_ENTITY: Final[str] = "temp_sensor_entity_id"
CONF_HEATER_SWITCH_ENTITY: Final[str] = "heater_switch_entity_id"
CONF_HYSTERESIS: Final[str] = "hysteresis"
CONF_MASTER_ENABLED: Final[str] = "master_enabled"
CONF_TARGET_TEMP: Final[str] = "target_temp"
CONF_NAME: Final[str] = "name"

# Standardvärden vid nykonfiguration och migrering
DEFAULT_NAME: Final[str] = "Golvvärmekontroll"
DEFAULT_HYSTERESIS: Final[float] = 0.5
DEFAULT_TARGET_TEMP: Final[float] = 20.0
