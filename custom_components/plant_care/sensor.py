"""Sensors for Plant Care."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PlantCareConfigEntry
from .const import FERTILIZE, KINDS, WATER
from .entity import HubEntity, PlantEntity
from .manager import PlantCareManager

LAST_KEYS = {WATER: "last_watered", FERTILIZE: "last_fertilized"}
NEXT_KEYS = {WATER: "next_watering", FERTILIZE: "next_fertilizing"}
DUE_KEYS = {WATER: "plants_need_water", FERTILIZE: "plants_need_fertilizer"}

SPECIES_ATTRS = (
    "display_pid", "alias", "category", "origin",
    "min_temp", "max_temp", "min_env_humid", "max_env_humid",
    "min_soil_moist", "max_soil_moist", "min_light_lux", "max_light_lux",
    "min_dli", "max_dli", "image_url",
)  # fmt: skip


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    manager = entry.runtime_data
    for sid, plant in manager.plants.items():
        entities: list[SensorEntity] = []
        for kind in KINDS:
            entities.append(LastCareSensor(manager, sid, kind))
            entities.append(NextCareSensor(manager, sid, kind))
        if plant.species:
            entities.append(SpeciesSensor(manager, sid))
        async_add_entities(entities, config_subentry_id=sid)
    async_add_entities(
        [LastScannedSensor(manager)] + [DuePlantsSensor(manager, k) for k in KINDS]
    )


class LastCareSensor(PlantEntity, SensorEntity):
    """When the plant was last watered / fertilized."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, manager: PlantCareManager, plant_id: str, kind: str) -> None:
        super().__init__(manager, plant_id, LAST_KEYS[kind])
        self.kind = kind

    @property
    def native_value(self) -> datetime | None:
        return self.plant.last[self.kind] if self.plant else None


class NextCareSensor(PlantEntity, SensorEntity):
    """Date the next watering / fertilizing is due."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, manager: PlantCareManager, plant_id: str, kind: str) -> None:
        super().__init__(manager, plant_id, NEXT_KEYS[kind])
        self.kind = kind

    @property
    def native_value(self) -> date | None:
        return self.plant.next_due(self.kind) if self.plant else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "days_overdue": self.plant.days_overdue(self.kind) if self.plant else None,
            "interval_days": self.plant.intervals[self.kind] if self.plant else None,
        }


class SpeciesSensor(PlantEntity, SensorEntity):
    """Species with OpenPlantBook care ranges as attributes."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: PlantCareManager, plant_id: str) -> None:
        super().__init__(manager, plant_id, "species")

    @property
    def _info(self) -> dict[str, Any]:
        return (self.plant and self.manager.species_info(self.plant.species)) or {}

    @property
    def native_value(self) -> str | None:
        return self.plant.species_display or self.plant.species if self.plant else None

    @property
    def entity_picture(self) -> str | None:
        return self._info.get("image_url")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self._info
        attrs = {k: info[k] for k in SPECIES_ATTRS if info.get(k) not in (None, "")}
        attrs["pid"] = self.plant.species if self.plant else None
        names = [
            n["name"]
            for n in info.get("common_names") or []
            if n.get("language_code") == self.hass.config.language
        ]
        if names:
            attrs["common_names"] = names
        return attrs


class LastScannedSensor(HubEntity, SensorEntity):
    """Plant of the most recent NFC tag scan; attributes hold its entity ids."""

    def __init__(self, manager: PlantCareManager) -> None:
        super().__init__(manager, "last_scanned", "sensor")

    @property
    def native_value(self) -> str | None:
        scan = self.manager.last_scan
        if not scan or (plant := self.manager.plants.get(scan["plant_id"])) is None:
            return None
        return plant.name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        scan = self.manager.last_scan
        if not scan or scan["plant_id"] not in self.manager.plants:
            return {}
        attrs = {k: v for k, v in scan.items() if k != "name"}
        attrs["entities"] = self.manager.entity_ids(scan["plant_id"])
        return attrs


class DuePlantsSensor(HubEntity, SensorEntity):
    """Number of plants needing water / fertilizer, names as attribute."""

    def __init__(self, manager: PlantCareManager, kind: str) -> None:
        super().__init__(manager, DUE_KEYS[kind], "sensor")
        self.kind = kind

    @property
    def native_value(self) -> int:
        return len(self.manager.due_plants(self.kind))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        due = self.manager.due_plants(self.kind)
        return {
            "plants": [p.name for p in due],
            "overdue_days": {p.name: p.days_overdue(self.kind) for p in due},
            "device_ids": [self.manager.device_id(p.plant_id) for p in due],
        }
