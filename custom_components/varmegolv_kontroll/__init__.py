# Version: 2026-12-05 - Tillagt CONFIG_SCHEMA, typad runtime_data och korrigerad v1->v2-migrering
"""Initiering och livscykelhantering för integrationen Golvvärmekontroll."""

import logging
from dataclasses import dataclass
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_NAME,
    CONF_TARGET_TEMP,
    DEFAULT_NAME,
    DEFAULT_TARGET_TEMP,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: Final[list[Platform]] = [Platform.CLIMATE]

# Integrationen konfigureras uteslutande via ConfigEntry i användargränssnittet
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class VarmegolvRuntimeData:
    """Typad körtidsdata för en konfigurationspost i Golvvärmekontroll."""

    entry_id: str


type VarmegolvConfigEntry = ConfigEntry[VarmegolvRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registrerar integrationens domän vid uppstart av Home Assistant."""
    _LOGGER.info("Golvvärmekontroll-komponenten (domän: %s) registreras.", DOMAIN)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VarmegolvConfigEntry) -> bool:
    """Sätter upp en konfigurationspost och vidarebefordrar dess plattformar."""
    _LOGGER.info(
        "Sätter upp Golvvärmekontroll-post '%s' (v%s, ID: %s)",
        entry.title,
        entry.version,
        entry.entry_id,
    )
    entry.runtime_data = VarmegolvRuntimeData(entry_id=entry.entry_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_update_listener))
    _LOGGER.info(
        "Golvvärmekontroll-post '%s' har satts upp framgångsrikt.", entry.title
    )
    return True


async def _options_update_listener(
    hass: HomeAssistant, entry: VarmegolvConfigEntry
) -> None:
    """Loggar alternativuppdateringar som hanteras live av klimatentiteten."""
    _LOGGER.debug(
        "Global lyssnare för '%s': alternativ uppdaterade, hanteras live av entiteten.",
        entry.title,
    )


async def async_unload_entry(hass: HomeAssistant, entry: VarmegolvConfigEntry) -> bool:
    """Laddar ur plattformar och städar resurser för en konfigurationspost."""
    _LOGGER.info(
        "Laddar ur Golvvärmekontroll-post '%s' (ID: %s)",
        entry.title,
        entry.entry_id,
    )
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        _LOGGER.info(
            "Golvvärmekontroll-post '%s' har laddats ur framgångsrikt.", entry.title
        )
    else:
        _LOGGER.error(
            "Misslyckades med att ladda ur plattformar för Golvvärmekontroll-post '%s'.",
            entry.title,
        )
    return unload_ok


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrerar äldre konfigurationsposter från version 1 till version 2."""
    _LOGGER.debug(
        "Kontrollerar migrering för '%s' från v%s",
        config_entry.title,
        config_entry.version,
    )
    if config_entry.version == 1:
        _LOGGER.info("Migrerar config entry '%s' från v1 till v2.", config_entry.title)
        new_data = {**config_entry.data}
        new_options = {**config_entry.options}
        # Rensa bort äldre fält som inte längre används i v2
        new_data.pop("thermostat_entity_id", None)
        new_options.pop("thermostat_entity_id", None)
        if CONF_NAME not in new_data:
            new_data[CONF_NAME] = config_entry.title or DEFAULT_NAME
        if CONF_TARGET_TEMP not in new_data:
            new_data[CONF_TARGET_TEMP] = DEFAULT_TARGET_TEMP
        # Uppdatera både data, options och version via async_update_entry (direkt tilldelning är förbjuden i HA 2026+)
        hass.config_entries.async_update_entry(
            config_entry,
            data=new_data,
            options=new_options,
            version=2,
        )
        _LOGGER.info("Migrering av '%s' till v2 slutförd.", config_entry.title)
    return True
