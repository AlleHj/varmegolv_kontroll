# Version: 2026-12-05 - Enhetstester för ConfigFlow, validering, dubblettskydd och OptionsFlow
"""Tester för konfigurations- och alternativflöden i varmegolv_kontroll."""

from unittest.mock import patch

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.varmegolv_kontroll.const import (
    CONF_HEATER_SWITCH_ENTITY,
    CONF_HYSTERESIS,
    CONF_MASTER_ENABLED,
    CONF_NAME,
    CONF_TARGET_TEMP,
    CONF_TEMP_SENSOR_ENTITY,
    DOMAIN,
)

TEST_DATA = {
    CONF_NAME: "Golvvärmekontroll",
    CONF_TEMP_SENSOR_ENTITY: "sensor.badrum_temp",
    CONF_HEATER_SWITCH_ENTITY: "switch.golvvarme_aktor",
    CONF_HYSTERESIS: 0.5,
    CONF_TARGET_TEMP: 20.0,
    CONF_MASTER_ENABLED: True,
}


async def test_config_flow_and_options_flow_persistence(hass: HomeAssistant) -> None:
    """Verifierar användarflöde, skapande av ConfigEntry och förifyllda värden i OptionsFlow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch(
        "custom_components.varmegolv_kontroll.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input=TEST_DATA,
        )
        await hass.async_block_till_done()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    entry = result["result"]

    # Initiera OptionsFlow och kontrollera att värden är förifyllda
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "init"

    schema = result["data_schema"]
    assert schema is not None
    defaults = {}
    for key in schema.schema:
        value = key.default() if callable(key.default) else key.default
        if value is not vol.UNDEFINED:
            defaults[key.schema] = value

    assert defaults[CONF_TEMP_SENSOR_ENTITY] == TEST_DATA[CONF_TEMP_SENSOR_ENTITY]
    assert defaults[CONF_HEATER_SWITCH_ENTITY] == TEST_DATA[CONF_HEATER_SWITCH_ENTITY]
    assert defaults[CONF_HYSTERESIS] == TEST_DATA[CONF_HYSTERESIS]
    assert defaults[CONF_MASTER_ENABLED] == TEST_DATA[CONF_MASTER_ENABLED]

    # Spara nya alternativ i OptionsFlow
    updated_options = {
        CONF_TEMP_SENSOR_ENTITY: "sensor.hall_temp",
        CONF_HEATER_SWITCH_ENTITY: "switch.hall_aktor",
        CONF_HYSTERESIS: 0.8,
        CONF_MASTER_ENABLED: False,
    }
    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input=updated_options
    )
    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_HYSTERESIS] == 0.8
    assert entry.options[CONF_MASTER_ENABLED] is False


async def test_config_flow_empty_name_and_duplicate_abort(hass: HomeAssistant) -> None:
    """Verifierar fel vid tomt namn samt avbrott vid dubblett av unique_id."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    bad_input = {**TEST_DATA, CONF_NAME: "   "}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=bad_input
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_NAME: "name_empty"}

    with patch(
        "custom_components.varmegolv_kontroll.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=TEST_DATA
        )
        assert result["type"] == FlowResultType.CREATE_ENTRY

    # Försök skapa dubblett med samma namn
    dup = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    dup_result = await hass.config_entries.flow.async_configure(
        dup["flow_id"], user_input=TEST_DATA
    )
    assert dup_result["type"] == FlowResultType.ABORT
    assert dup_result["reason"] == "already_configured"
