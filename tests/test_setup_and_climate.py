# Version: 2026-12-05 - Skarpa integrationstester för enhetsregistrering, native_*-attribut, styrning och återställning
"""Integrationstester för laddning, enhetsregister, klimatstyrning och tillståndsåterställning."""

import logging
from typing import Any

import pytest
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers import (
    restore_state as rs,
)
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.varmegolv_kontroll.const import (
    CONF_HEATER_SWITCH_ENTITY,
    CONF_HYSTERESIS,
    CONF_MASTER_ENABLED,
    CONF_NAME,
    CONF_TARGET_TEMP,
    CONF_TEMP_SENSOR_ENTITY,
    DOMAIN,
)

FORBIDDEN_WARNING_TERMS: tuple[str, ...] = (
    "deprecated",
    "_attr_temperature_unit",
    "current_temperature",
    "target_temperature",
)


def _create_mock_entry(
    *,
    version: int = 2,
    data_overrides: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
) -> MockConfigEntry:
    """Skapar en realistisk MockConfigEntry med heltalsversion precis som i produktion."""
    data: dict[str, Any] = {
        CONF_NAME: "Badrum",
        CONF_TEMP_SENSOR_ENTITY: "sensor.badrum_temp",
        CONF_HEATER_SWITCH_ENTITY: "switch.golvvarme_relais",
        CONF_HYSTERESIS: 0.5,
        CONF_TARGET_TEMP: 22.0,
        CONF_MASTER_ENABLED: True,
    }
    if data_overrides:
        data.update(data_overrides)
    return MockConfigEntry(
        domain=DOMAIN,
        title=str(data.get(CONF_NAME, "Badrum")),
        version=version,
        unique_id="varmegolv_kontroll_badrum",
        data=data,
        options=options or {},
    )


def _register_mock_switch(
    hass: HomeAssistant, entity_id: str, initial_state: str = STATE_OFF
) -> list[ServiceCall]:
    """Registrerar en simulerad switch-entitet samt turn_on/turn_off-tjänster som uppdaterar dess tillstånd."""
    hass.states.async_set(entity_id, initial_state)
    calls: list[ServiceCall] = []

    async def _handle_switch(call: ServiceCall) -> None:
        """Uppdaterar switchens tillstånd i hass.states vid anrop av turn_on/turn_off."""
        calls.append(call)
        target = call.data.get(ATTR_ENTITY_ID)
        new_state = STATE_ON if call.service == SERVICE_TURN_ON else STATE_OFF
        if isinstance(target, str):
            hass.states.async_set(target, new_state)
        elif isinstance(target, list):
            for ent in target:
                hass.states.async_set(ent, new_state)

    hass.services.async_register("switch", SERVICE_TURN_ON, _handle_switch)
    hass.services.async_register("switch", SERVICE_TURN_OFF, _handle_switch)
    return calls


def _assert_no_errors_or_deprecations(caplog: pytest.LogCaptureFixture) -> None:
    """Kontrollerar att caplog saknar ERROR-poster och utfasningsvarningar."""
    errors = [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]
    assert not errors, f"Oväntade ERROR-loggar hittades: {errors}"

    deprecation_warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and any(term in record.getMessage() for term in FORBIDDEN_WARNING_TERMS)
    ]
    assert not deprecation_warnings, (
        f"Utfasningsvarningar hittades: {deprecation_warnings}"
    )


async def test_setup_registers_entity_and_device_with_string_sw_version(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Verifierar att climate-entitet och enhet registreras utan fel samt att sw_version är str."""
    caplog.set_level(logging.DEBUG)
    hass.states.async_set("sensor.badrum_temp", "20.0")
    switch_calls = _register_mock_switch(hass, "switch.golvvarme_relais", STATE_OFF)

    entry = _create_mock_entry(version=2)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # 1. Verifiera Entity Registry och hass.states
    entity_reg = er.async_get(hass)
    entries = er.async_entries_for_config_entry(entity_reg, entry.entry_id)
    assert len(entries) == 1, "Förväntade exakt en registrerad climate-entitet"
    climate_entity_id = entries[0].entity_id
    assert climate_entity_id.startswith("climate.")

    climate_state = hass.states.get(climate_entity_id)
    assert climate_state is not None, "Climate-entiteten saknas i hass.states"
    assert climate_state.state == HVACMode.HEAT
    assert climate_state.attributes[ATTR_TEMPERATURE] == 22.0
    assert climate_state.attributes[ATTR_CURRENT_TEMPERATURE] == 20.0

    # 2. Verifiera Device Registry och att sw_version är str | None
    device_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_reg, entry.entry_id)
    assert len(devices) == 1, "Enheten skapades inte i Device Registry"
    device = devices[0]
    assert (DOMAIN, entry.entry_id) in device.identifiers
    assert device.sw_version is None or isinstance(device.sw_version, str)
    assert device.sw_version == "2"

    # 3. Vid 20.0 °C <= 21.75 °C (mål 22.0 - hysteres 0.5 / 2) ska värmaren ha slagits på
    assert len(switch_calls) == 1
    assert switch_calls[0].service == SERVICE_TURN_ON
    assert hass.states.get("switch.golvvarme_relais").state == STATE_ON

    # 4. Tillståndsuppdateringar på temperatursensorn (inom dödband respektive över övre gräns)
    hass.states.async_set("sensor.badrum_temp", "22.0")
    await hass.async_block_till_done()
    assert (
        hass.states.get(climate_entity_id).attributes[ATTR_CURRENT_TEMPERATURE] == 22.0
    )
    assert (
        hass.states.get(climate_entity_id).attributes[ATTR_HVAC_ACTION]
        == HVACAction.HEATING
    )
    assert len(switch_calls) == 1  # Ingen avstängning inom dödbandet

    hass.states.async_set("sensor.badrum_temp", "22.3")
    await hass.async_block_till_done()
    assert len(switch_calls) == 2
    assert switch_calls[1].service == SERVICE_TURN_OFF
    assert (
        hass.states.get(climate_entity_id).attributes[ATTR_HVAC_ACTION]
        == HVACAction.IDLE
    )

    # 5. Verifiera noll ERROR och noll utfasningsvarningar i caplog
    _assert_no_errors_or_deprecations(caplog)


async def test_climate_services_and_unavailable_sensor(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Verifierar set_temperature, set_hvac_mode, turn_off/turn_on och hantering av otillgänglig sensor."""
    hass.states.async_set("sensor.badrum_temp", "21.0")
    _register_mock_switch(hass, "switch.golvvarme_relais", STATE_ON)

    entry = _create_mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_id = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[
        0
    ].entity_id

    # Ändra måltemperatur via climate.set_temperature
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: entity_id, ATTR_TEMPERATURE: 20.0},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes[ATTR_TEMPERATURE] == 20.0
    assert hass.states.get("switch.golvvarme_relais").state == STATE_OFF

    # Stäng av via climate.turn_off och slå på via climate.turn_on
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == HVACMode.OFF
    assert hass.states.get(entity_id).attributes[ATTR_HVAC_ACTION] == HVACAction.OFF

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == HVACMode.HEAT

    # Sätt HVAC-läge direkt till OFF
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: entity_id, "hvac_mode": HVACMode.OFF},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == HVACMode.OFF

    # Testa STATE_UNAVAILABLE, STATE_UNKNOWN och ogiltig sträng på sensorn
    for invalid_val in (STATE_UNAVAILABLE, STATE_UNKNOWN, "ogiltigt_varde"):
        hass.states.async_set("sensor.badrum_temp", invalid_val)
        await hass.async_block_till_done()
        assert hass.states.get(entity_id).attributes[ATTR_CURRENT_TEMPERATURE] is None

    _assert_no_errors_or_deprecations(caplog)


async def test_restore_state_and_unload(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Verifierar att måltemperatur (ATTR_TEMPERATURE) och läge återställs vid omstart samt att unload städar upp."""
    rs.async_get(hass)._async_load_stored_states(
        [
            {
                "state": State(
                    "climate.badrum",
                    HVACMode.OFF,
                    {ATTR_TEMPERATURE: 24.5},
                ).as_dict(),
                "last_seen": dt_util.utcnow().isoformat(),
            }
        ]
    )
    hass.states.async_set("sensor.badrum_temp", "20.0")
    _register_mock_switch(hass, "switch.golvvarme_relais", STATE_OFF)

    entry = _create_mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_id = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[
        0
    ].entity_id
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == HVACMode.OFF
    assert state.attributes[ATTR_TEMPERATURE] == 24.5

    # Uppdatera options live
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_TEMP_SENSOR_ENTITY: "sensor.badrum_temp",
            CONF_HEATER_SWITCH_ENTITY: "switch.golvvarme_relais",
            CONF_HYSTERESIS: 1.0,
            CONF_MASTER_ENABLED: True,
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == HVACMode.HEAT

    # Ladda ur integrationen
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    _assert_no_errors_or_deprecations(caplog)


async def test_migrate_v1_entry(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Verifierar att en v1-post migreras till v2 och laddas utan fel."""
    hass.states.async_set("sensor.badrum_temp", "21.0")
    _register_mock_switch(hass, "switch.golvvarme_relais", STATE_OFF)
    async_mock_service(hass, "switch", SERVICE_TURN_ON)

    v1_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Gammal Termostat",
        version=1,
        data={
            "thermostat_entity_id": "climate.old_unused",
            CONF_TEMP_SENSOR_ENTITY: "sensor.badrum_temp",
            CONF_HEATER_SWITCH_ENTITY: "switch.golvvarme_relais",
        },
    )
    v1_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(v1_entry.entry_id)
    await hass.async_block_till_done()

    assert v1_entry.version == 2
    assert "thermostat_entity_id" not in v1_entry.data
    assert v1_entry.data[CONF_NAME] == "Gammal Termostat"
    assert v1_entry.data[CONF_TARGET_TEMP] == 20.0

    v1_devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), v1_entry.entry_id
    )
    assert len(v1_devices) == 1
    device = v1_devices[0]
    assert device.sw_version == "2"
    _assert_no_errors_or_deprecations(caplog)
