# Version: 2026-12-05 - Strikt typning och fullständiga svenska docstrings i ConfigFlow och OptionsFlow
"""Konfigurations- och alternativflöde för Golvvärmekontroll."""

from typing import Any, override

import probatio as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_HEATER_SWITCH_ENTITY,
    CONF_HYSTERESIS,
    CONF_MASTER_ENABLED,
    CONF_NAME,
    CONF_TARGET_TEMP,
    CONF_TEMP_SENSOR_ENTITY,
    DEFAULT_HYSTERESIS,
    DEFAULT_NAME,
    DEFAULT_TARGET_TEMP,
    DOMAIN,
)


class VarmegolvConfigFlow(ConfigFlow, domain=DOMAIN):
    """Hanterar UI-baserad konfiguration av nya instanser av Golvvärmekontroll."""

    VERSION = 2

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Visar och validerar användarformuläret vid nyinstallation."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input[CONF_NAME]).strip()
            if not name:
                errors[CONF_NAME] = "name_empty"
            else:
                # Skapa deterministiskt unikt ID baserat på namnet för att hindra dubbletter
                unique_id_candidate = f"{DOMAIN}_{slugify(name)}"
                await self.async_set_unique_id(unique_id_candidate)
                self._abort_if_unique_id_configured()
                cleaned_input = {**user_input, CONF_NAME: name}
                return self.async_create_entry(title=name, data=cleaned_input)

        data_schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(CONF_TEMP_SENSOR_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["sensor", "input_number"]),
                ),
                vol.Required(CONF_HEATER_SWITCH_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="switch"),
                ),
                vol.Optional(CONF_HYSTERESIS, default=DEFAULT_HYSTERESIS): vol.Coerce(
                    float
                ),
                vol.Optional(CONF_TARGET_TEMP, default=DEFAULT_TARGET_TEMP): vol.Coerce(
                    float
                ),
                vol.Optional(CONF_MASTER_ENABLED, default=True): bool,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
            description_placeholders={"component_name": DEFAULT_NAME},
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Returnerar hanteraren för integrationens alternativflöde."""
        return VarmegolvOptionsFlowHandler(config_entry)


class VarmegolvOptionsFlowHandler(OptionsFlow):
    """Hanterar ändring av sensorer, switch, hysteres och huvudläge efter installation."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Läser in sammanfogade grundvärden från konfigurationspostens data och options."""
        self.current_data: dict[str, Any] = {
            **config_entry.data,
            **config_entry.options,
        }

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Visar och sparar alternativformuläret för en befintlig termostatinstans."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options_data_to_save: dict[str, Any] = {
                CONF_TEMP_SENSOR_ENTITY: user_input.get(CONF_TEMP_SENSOR_ENTITY),
                CONF_HEATER_SWITCH_ENTITY: user_input.get(CONF_HEATER_SWITCH_ENTITY),
                CONF_HYSTERESIS: user_input.get(CONF_HYSTERESIS),
                CONF_MASTER_ENABLED: user_input.get(CONF_MASTER_ENABLED),
            }
            return self.async_create_entry(title="", data=options_data_to_save)

        title = self.config_entry.title or DEFAULT_NAME

        options_schema = vol.Schema(
            {
                vol.Required(
                    CONF_TEMP_SENSOR_ENTITY,
                    default=self.current_data.get(CONF_TEMP_SENSOR_ENTITY),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["sensor", "input_number"]),
                ),
                vol.Required(
                    CONF_HEATER_SWITCH_ENTITY,
                    default=self.current_data.get(CONF_HEATER_SWITCH_ENTITY),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="switch"),
                ),
                vol.Optional(
                    CONF_HYSTERESIS,
                    default=self.current_data.get(CONF_HYSTERESIS, DEFAULT_HYSTERESIS),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_MASTER_ENABLED,
                    default=self.current_data.get(CONF_MASTER_ENABLED, True),
                ): bool,
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=options_schema,
            errors=errors,
            description_placeholders={"component_name": title},
        )
