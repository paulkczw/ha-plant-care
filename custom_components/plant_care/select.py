"""Current plant select: set by NFC scans or dashboards."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PlantCareConfigEntry
from .const import DOMAIN
from .entity import HubEntity
from .manager import PlantCareManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the current plant select."""
    async_add_entities([CurrentPlantSelect(entry.runtime_data)])


class CurrentPlantSelect(HubEntity, SelectEntity):
    """The plant dashboards show; attributes hold its entity ids."""

    def __init__(self, manager: PlantCareManager) -> None:
        super().__init__(manager, "plant", "select")

    @property
    def options(self) -> list[str]:
        return sorted(p.name for p in self.manager.plants.values())

    @property
    def current_option(self) -> str | None:
        plant = self.manager.current
        return plant.name if plant else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        plant = self.manager.current
        if plant is None:
            return {}
        return {
            "plant_id": plant.plant_id,
            "object_id": plant.object_id,
            "device_id": self.manager.device_id(plant.plant_id),
            "entities": self.manager.entity_ids(plant.plant_id),
        }

    async def async_select_option(self, option: str) -> None:
        plant = self.manager.plant_by_name(option)
        if plant is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_plant"
            )
        self.manager.async_select(plant.plant_id)
