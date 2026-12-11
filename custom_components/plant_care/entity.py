"""Base entities for Plant Care."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, PLANT_ENTITY_KEYS
from .manager import Plant, PlantCareManager


_PLATFORM_OF = {key: str(platform) for platform, key in PLANT_ENTITY_KEYS}


class PlantCareEntity(Entity):
    """Entity that refreshes whenever the manager signals a change."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: PlantCareManager, key: str) -> None:
        self.manager = manager
        self._attr_translation_key = key

    async def async_added_to_hass(self) -> None:
        """Subscribe to updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self.manager.signal, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class PlantEntity(PlantCareEntity):
    """Entity belonging to one plant device."""

    def __init__(self, manager: PlantCareManager, plant_id: str, key: str) -> None:
        super().__init__(manager, key)
        self.plant_id = plant_id
        plant = manager.plants[plant_id]
        self._attr_unique_id = f"{plant_id}_{key}"
        # english, stable ids independent of the UI language; only used on first registration
        self.entity_id = f"{_PLATFORM_OF[key]}.{plant.object_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, plant_id)},
            name=plant.name,
            manufacturer="Plant Care",
            model=plant.species_display,
        )

    @property
    def plant(self) -> Plant | None:
        """The plant, None after it was removed."""
        return self.manager.plants.get(self.plant_id)

    @property
    def available(self) -> bool:
        """Unavailable once the plant is gone."""
        return self.plant is not None


class HubEntity(PlantCareEntity):
    """Entity summarising all plants."""

    def __init__(self, manager: PlantCareManager, key: str, platform: str) -> None:
        super().__init__(manager, key)
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self.entity_id = f"{platform}.plant_care_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Plant Care",
            manufacturer="Plant Care",
            entry_type=DeviceEntryType.SERVICE,
        )
