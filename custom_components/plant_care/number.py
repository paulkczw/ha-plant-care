"""Interval numbers for Plant Care."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PlantCareConfigEntry
from .const import INTERVAL_KEYS, KINDS
from .entity import PlantEntity
from .manager import PlantCareManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up interval numbers."""
    manager = entry.runtime_data
    for sid in manager.plants:
        async_add_entities(
            [IntervalNumber(manager, sid, kind) for kind in KINDS],
            config_subentry_id=sid,
        )


class IntervalNumber(PlantEntity, NumberEntity):
    """Days between two waterings / fertilizings."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = 365
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.DAYS

    def __init__(self, manager: PlantCareManager, plant_id: str, kind: str) -> None:
        super().__init__(manager, plant_id, INTERVAL_KEYS[kind])
        self.kind = kind

    @property
    def native_value(self) -> float | None:
        return self.plant.intervals[self.kind] if self.plant else None

    async def async_set_native_value(self, value: float) -> None:
        self.manager.async_set_interval(self.plant_id, self.kind, int(value))
