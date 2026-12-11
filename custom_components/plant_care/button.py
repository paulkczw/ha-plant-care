"""Buttons for Plant Care."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PlantCareConfigEntry
from .const import FERTILIZE, KINDS, WATER

KEYS = {WATER: "watered", FERTILIZE: "fertilized"}
from .entity import PlantEntity
from .manager import PlantCareManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    manager = entry.runtime_data
    for sid in manager.plants:
        async_add_entities(
            [CareButton(manager, sid, kind) for kind in KINDS], config_subentry_id=sid
        )


class CareButton(PlantEntity, ButtonEntity):
    """Log watering / fertilizing now."""

    def __init__(self, manager: PlantCareManager, plant_id: str, kind: str) -> None:
        super().__init__(manager, plant_id, KEYS[kind])
        self.kind = kind

    async def async_press(self) -> None:
        self.manager.async_log([self.plant_id], [self.kind])
