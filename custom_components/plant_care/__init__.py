"""Plant Care: care log, reminders and NFC tags for house plants."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .manager import PlantCareManager
from .services import async_setup_services

type PlantCareConfigEntry = ConfigEntry[PlantCareManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PlantCareConfigEntry) -> bool:
    """Set up Plant Care from a config entry."""
    manager = PlantCareManager(hass, entry)
    await manager.async_setup()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_remove_stale_entities(hass, entry)
    manager.async_sync_registry()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    entry.async_create_background_task(
        hass, manager.async_refresh_species(), f"{DOMAIN}_species"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PlantCareConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.async_shutdown()
        await entry.runtime_data.async_flush()
    return unloaded


@callback
def _async_remove_stale_entities(hass: HomeAssistant, entry: PlantCareConfigEntry) -> None:
    """Drop registry entries this entry no longer provides (renamed keys, removed species)."""
    reg = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(reg, entry.entry_id):
        if not hass.states.get(entity.entity_id) and entity.disabled_by is None:
            reg.async_remove(entity.entity_id)


async def _async_update_listener(
    hass: HomeAssistant, entry: PlantCareConfigEntry
) -> None:
    """Reload only when plants were added, removed or renamed; else refresh."""
    manager = entry.runtime_data
    before = manager.structure()
    await manager.async_delete_photos(manager.load_plants())
    if manager.structure() != before:
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        manager.async_sync_registry()
        manager.async_update()
