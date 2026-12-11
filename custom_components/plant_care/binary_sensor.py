"""Binary sensors for Plant Care."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PlantCareConfigEntry
from .const import FERTILIZE, KINDS, WATER
from .entity import PlantEntity
from .manager import PlantCareManager

KEYS = {WATER: "needs_water", FERTILIZE: "needs_fertilizer"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    manager = entry.runtime_data
    for sid in manager.plants:
        async_add_entities(
            [NeedsCareBinarySensor(manager, sid, kind) for kind in KINDS],
            config_subentry_id=sid,
        )


class NeedsCareBinarySensor(PlantEntity, BinarySensorEntity):
    """On when the interval since the last care has passed."""

    def __init__(self, manager: PlantCareManager, plant_id: str, kind: str) -> None:
        super().__init__(manager, plant_id, KEYS[kind])
        self.kind = kind

    @property
    def is_on(self) -> bool | None:
        return self.plant.is_due(self.kind) if self.plant else None
