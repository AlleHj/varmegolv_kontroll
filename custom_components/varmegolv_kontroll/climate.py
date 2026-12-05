# Version: 2026-12-05 - Migrerad till native_*-attribut, strängsäkrad DeviceInfo och asynkron tjänstestyrning
"""Climate-plattform för styrning av golvvärme med hysteres och tillståndsåterställning."""

import logging
from collections.abc import Callable
from typing import Any, override

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    EVENT_HOMEASSISTANT_START,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
)
from homeassistant.helpers.restore_state import RestoreEntity

from . import VarmegolvConfigEntry
from .const import (
    CONF_HEATER_SWITCH_ENTITY,
    CONF_HYSTERESIS,
    CONF_MASTER_ENABLED,
    CONF_TARGET_TEMP,
    CONF_TEMP_SENSOR_ENTITY,
    DEFAULT_HYSTERESIS,
    DEFAULT_TARGET_TEMP,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: VarmegolvConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Skapar och registrerar klimatentiteten för angiven konfigurationspost."""
    _LOGGER.info(
        "Sätter upp climate-entitet för '%s' (%s) v%s",
        config_entry.title,
        config_entry.entry_id,
        config_entry.version,
    )
    config_data: dict[str, Any] = {**config_entry.data, **config_entry.options}
    controller = VarmegolvClimate(hass, config_entry, config_data)
    async_add_entities([controller])


class VarmegolvClimate(ClimateEntity, RestoreEntity):
    """Virtuell termostatentitet som styr en värmeswitch utifrån temperatursensor och hysteres."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: VarmegolvConfigEntry,
        config_data: dict[str, Any],
    ) -> None:
        """Initierar klimatentiteten, dess enhetsmetadata och grundinställningar."""
        self.hass = hass
        self._config_entry = config_entry
        self._config_data = config_data
        self._attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
        self._temp_sensor_entity_id: str | None = self._config_data.get(
            CONF_TEMP_SENSOR_ENTITY
        )
        self._heater_switch_entity_id: str | None = self._config_data.get(
            CONF_HEATER_SWITCH_ENTITY
        )
        self._hysteresis: float = float(
            self._config_data.get(CONF_HYSTERESIS, DEFAULT_HYSTERESIS)
        )
        self._attr_unique_id = f"{config_entry.entry_id}_thermostat"

        # Källsensorns state i HA:s tillståndsmaskin samt target_temp anges i systemets
        # konfigurerade temperaturenhet; genom att matcha native_temperature_unit mot denna
        # undviks oavsiktlig dubbelkonvertering i ClimateEntity.
        self._attr_native_temperature_unit = hass.config.units.temperature_unit
        self._attr_native_current_temperature = None
        self._attr_native_target_temperature = float(
            self._config_data.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP)
        )

        initial_master_enabled = bool(self._config_data.get(CONF_MASTER_ENABLED, True))
        self._attr_hvac_mode = HVACMode.HEAT if initial_master_enabled else HVACMode.OFF

        # Samtliga strängfält i DeviceInfo konverteras explicit till str för att uppfylla
        # strikt körtidsvalidering i Device Registry (HA Core 2026.11+).
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            name=str(config_entry.title),
            manufacturer="Anpassad Komponent AB",
            model="Golvvärmetermostat v2.2",
            sw_version=str(config_entry.version),
        )
        self._listeners: list[Callable[[], None]] = []
        _LOGGER.debug(
            "[%s] __init__: TargetTemp=%s, HVACMode=%s",
            self._config_entry.title,
            self._attr_native_target_temperature,
            self._attr_hvac_mode,
        )

    @property
    @override
    def hvac_action(self) -> HVACAction:
        """Returnerar aktuell driftåtgärd baserat på termostatläge och switchens tillstånd."""
        if self._attr_hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self._heater_switch_entity_id:
            heater_state = self.hass.states.get(self._heater_switch_entity_id)
            if heater_state and heater_state.state == STATE_ON:
                return HVACAction.HEATING
        return HVACAction.IDLE

    @override
    async def async_added_to_hass(self) -> None:
        """Återställer föregående tillstånd, registrerar lyssnare och utför initial reglering."""
        await super().async_added_to_hass()
        _LOGGER.debug("[%s] async_added_to_hass: Startar.", self._config_entry.title)
        initial_target_temp = float(
            self._config_data.get(CONF_TARGET_TEMP, DEFAULT_TARGET_TEMP)
        )
        initial_master_enabled = bool(self._config_data.get(CONF_MASTER_ENABLED, True))
        default_hvac_mode = HVACMode.HEAT if initial_master_enabled else HVACMode.OFF

        last_state = await self.async_get_last_state()
        if last_state is not None:
            _LOGGER.debug(
                "[%s] Återställer från last_state (state=%s, attributes=%s)",
                self._config_entry.title,
                last_state.state,
                last_state.attributes,
            )
            # Läs måltemperatur från attributet "temperature" (ATTR_TEMPERATURE)
            restored_temp = last_state.attributes.get(ATTR_TEMPERATURE)
            if restored_temp is not None:
                try:
                    self._attr_native_target_temperature = float(restored_temp)
                except TypeError, ValueError:
                    self._attr_native_target_temperature = initial_target_temp
            else:
                self._attr_native_target_temperature = initial_target_temp

            # Klimatentitetens HVAC-läge sparas primärt i last_state.state (fallback till attribut)
            restored_mode_raw = last_state.attributes.get("hvac_mode") or (
                last_state.state
                if last_state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                else None
            )
            if restored_mode_raw:
                try:
                    self._attr_hvac_mode = HVACMode(restored_mode_raw)
                except ValueError:
                    _LOGGER.warning(
                        "[%s] Ogiltigt HVAC-läge '%s' vid återställning, använder konfiguration.",
                        self._config_entry.title,
                        restored_mode_raw,
                    )
                    self._attr_hvac_mode = default_hvac_mode
            else:
                self._attr_hvac_mode = default_hvac_mode
        else:
            self._attr_native_target_temperature = initial_target_temp
            self._attr_hvac_mode = default_hvac_mode

        self._config_entry.async_on_unload(
            self._config_entry.add_update_listener(self._async_options_updated)
        )
        self._setup_sensor_listeners()

        if not self.hass.is_running:
            start_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_START, self._async_home_assistant_started
            )
            self._listeners.append(start_unsub)
        else:
            await self._perform_initial_updates_and_control()

    async def _perform_initial_updates_and_control(self) -> None:
        """Läser in aktuellt sensorvärde, kör styrlogik och skriver tillstånd till HA."""
        if self._temp_sensor_entity_id:
            temp_sensor_state = self.hass.states.get(self._temp_sensor_entity_id)
            if temp_sensor_state is not None:
                self._update_from_temp_sensor_state(temp_sensor_state)
        await self._control_heating()
        self.async_write_ha_state()

    def _setup_sensor_listeners(self) -> None:
        """Registrerar tillståndslyssnare för temperatursensor och värmeswitch."""
        self._remove_listeners()
        if self._temp_sensor_entity_id:
            self._listeners.append(
                async_track_state_change_event(
                    self.hass,
                    [self._temp_sensor_entity_id],
                    self._async_temp_sensor_changed,
                )
            )
        if self._heater_switch_entity_id:
            self._listeners.append(
                async_track_state_change_event(
                    self.hass,
                    [self._heater_switch_entity_id],
                    self._async_heater_switch_changed,
                )
            )

    async def _async_home_assistant_started(self, event: Event[Any]) -> None:
        """Kör initial uppdatering och styrning när Home Assistant har startat klart."""
        _LOGGER.debug(
            "[%s] Home Assistant startad, utför initial reglering.",
            self._config_entry.title,
        )
        await self._perform_initial_updates_and_control()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Avregistrerar samtliga lyssnare innan entiteten tas bort från Home Assistant."""
        self._remove_listeners()
        await super().async_will_remove_from_hass()

    def _remove_listeners(self) -> None:
        """Kallar på avregistreringsfunktioner för alla aktiva händelselyssnare."""
        while self._listeners:
            self._listeners.pop()()

    async def _update_config_from_options(self) -> None:
        """Uppdaterar entitetens konfiguration och lyssnare när OptionsFlow sparats."""
        self._config_data = {
            **self._config_entry.data,
            **self._config_entry.options,
        }
        new_temp_sensor: str | None = self._config_data.get(CONF_TEMP_SENSOR_ENTITY)
        new_heater_switch: str | None = self._config_data.get(CONF_HEATER_SWITCH_ENTITY)
        listeners_need_reset = False

        if self._temp_sensor_entity_id != new_temp_sensor:
            self._temp_sensor_entity_id = new_temp_sensor
            listeners_need_reset = True
            _LOGGER.info(
                "[%s] Temperatursensor ändrad till: %s",
                self._config_entry.title,
                new_temp_sensor,
            )
        if self._heater_switch_entity_id != new_heater_switch:
            self._heater_switch_entity_id = new_heater_switch
            listeners_need_reset = True
            _LOGGER.info(
                "[%s] Värmeswitch ändrad till: %s",
                self._config_entry.title,
                new_heater_switch,
            )

        self._hysteresis = float(
            self._config_data.get(CONF_HYSTERESIS, DEFAULT_HYSTERESIS)
        )
        new_master_enabled = self._config_entry.options.get(CONF_MASTER_ENABLED)
        if new_master_enabled is not None:
            target_hvac_mode = (
                HVACMode.HEAT if bool(new_master_enabled) else HVACMode.OFF
            )
            if self._attr_hvac_mode != target_hvac_mode:
                self._attr_hvac_mode = target_hvac_mode
                _LOGGER.info(
                    "[%s] HVAC-läge uppdaterat till %s via alternativ.",
                    self._config_entry.title,
                    self._attr_hvac_mode,
                )

        if listeners_need_reset:
            self._setup_sensor_listeners()
            if self.hass.is_running:
                await self._perform_initial_updates_and_control()

    async def _async_options_updated(
        self, hass: HomeAssistant, entry: VarmegolvConfigEntry
    ) -> None:
        """Hanterar uppdaterade alternativ från konfigurationsposten live."""
        await self._update_config_from_options()
        await self._control_heating()
        self.async_write_ha_state()

    async def _async_temp_sensor_changed(
        self, event: Event[EventStateChangedData]
    ) -> None:
        """Reagerar på tillståndsändringar från den övervakade temperatursensorn."""
        new_state = event.data.get("new_state")
        if self._update_from_temp_sensor_state(new_state):
            await self._control_heating()
            self.async_write_ha_state()

    def _update_from_temp_sensor_state(self, state: State | None) -> bool:
        """Tolkar källsensorns tillstånd defensivt och returnerar True vid förändring."""
        changed = False
        if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            try:
                current_temp = float(state.state)
                if self._attr_native_current_temperature != current_temp:
                    self._attr_native_current_temperature = current_temp
                    changed = True
            except ValueError:
                _LOGGER.warning(
                    "[%s] Kunde inte tolka numerisk temperatur från %s: '%s'",
                    self._config_entry.title,
                    self._temp_sensor_entity_id,
                    state.state,
                )
                if self._attr_native_current_temperature is not None:
                    self._attr_native_current_temperature = None
                    changed = True
        elif self._attr_native_current_temperature is not None:
            _LOGGER.warning(
                "[%s] Temperatursensor %s är otillgänglig.",
                self._config_entry.title,
                self._temp_sensor_entity_id,
            )
            self._attr_native_current_temperature = None
            changed = True
        return changed

    @callback
    def _async_heater_switch_changed(self, event: Event[EventStateChangedData]) -> None:
        """Uppdaterar klimatentitetens rapporterade status när värmeswitchen ändras."""
        self.async_write_ha_state()

    async def _control_heating(self) -> None:
        """Reglerar värmeswitchen med hysteres kring måltemperaturen."""
        if self._attr_hvac_mode != HVACMode.HEAT:
            # Säkerställ att värmaren stängs av när termostaten är satt till OFF
            if self._heater_switch_entity_id:
                current_switch = self.hass.states.get(self._heater_switch_entity_id)
                if current_switch is not None and current_switch.state == STATE_ON:
                    await self._set_heater_state(turn_on=False)
            return

        current_temp = self._attr_native_current_temperature
        target_temp = self._attr_native_target_temperature
        if current_temp is None or target_temp is None:
            return

        if not self._heater_switch_entity_id:
            _LOGGER.warning(
                "[%s] Ingen värmeswitch konfigurerad för styrning.",
                self._config_entry.title,
            )
            return

        heater_state_obj = self.hass.states.get(self._heater_switch_entity_id)
        if heater_state_obj is None:
            _LOGGER.warning(
                "[%s] Värmeswitch %s hittades inte i Home Assistants tillstånd.",
                self._config_entry.title,
                self._heater_switch_entity_id,
            )
            return

        is_heater_on = heater_state_obj.state == STATE_ON
        # Beräkna nedre och övre omslagsgräns med halva hysteresen på vardera sida
        lower_bound = target_temp - (self._hysteresis / 2)
        upper_bound = target_temp + (self._hysteresis / 2)

        if is_heater_on and current_temp >= upper_bound:
            await self._set_heater_state(turn_on=False)
        elif not is_heater_on and current_temp <= lower_bound:
            await self._set_heater_state(turn_on=True)

    async def _set_heater_state(self, *, turn_on: bool) -> None:
        """Anropar switch.turn_on eller switch.turn_off helt asynkront i händelseloopen."""
        if not self._heater_switch_entity_id:
            return
        service_to_call = SERVICE_TURN_ON if turn_on else SERVICE_TURN_OFF
        try:
            await self.hass.services.async_call(
                "switch",
                service_to_call,
                {ATTR_ENTITY_ID: self._heater_switch_entity_id},
                blocking=True,
            )
        except Exception:
            _LOGGER.exception(
                "[%s] Fel vid anrop av switch.%s för '%s'",
                self._config_entry.title,
                service_to_call,
                self._heater_switch_entity_id,
            )

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Sätter ny måltemperatur, kör reglerlogik och publicerar uppdaterat tillstånd."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        new_target_temp = float(temperature)
        if new_target_temp == self._attr_native_target_temperature:
            return
        self._attr_native_target_temperature = new_target_temp
        await self._control_heating()
        self.async_write_ha_state()

    @override
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Byter aktivt HVAC-läge, synkroniserar options och uppdaterar värmestyrningen."""
        if hvac_mode not in self._attr_hvac_modes:
            _LOGGER.warning(
                "[%s] HVAC-läge %s stöds ej.", self._config_entry.title, hvac_mode
            )
            return
        if hvac_mode == self._attr_hvac_mode:
            return
        self._attr_hvac_mode = hvac_mode
        new_options = {
            **self._config_entry.options,
            CONF_MASTER_ENABLED: hvac_mode == HVACMode.HEAT,
        }
        self.hass.config_entries.async_update_entry(
            self._config_entry, options=new_options
        )
        await self._control_heating()
        self.async_write_ha_state()

    @override
    async def async_turn_on(self) -> None:
        """Slår på termostaten genom att växla till HVACMode.HEAT."""
        await self.async_set_hvac_mode(HVACMode.HEAT)

    @override
    async def async_turn_off(self) -> None:
        """Stänger av termostaten genom att växla till HVACMode.OFF."""
        await self.async_set_hvac_mode(HVACMode.OFF)
