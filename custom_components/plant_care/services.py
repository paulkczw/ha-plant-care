"""Plant Care actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import voluptuous as vol

from homeassistant.const import ATTR_AREA_ID, ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)

from .const import BOTH, DOMAIN, FERTILIZE, KINDS, WATER

if TYPE_CHECKING:
    from .manager import PlantCareManager

ATTR_FLOOR_ID = "floor_id"
ATTR_LABEL_ID = "label_id"
ATTR_KIND = "kind"
ATTR_WHEN = "when"

SERVICE_LOG_CARE = "log_care"
SERVICE_REFRESH_SPECIES = "refresh_species"

_IDS = vol.All(cv.ensure_list, [cv.string])

LOG_CARE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_KIND): vol.In([WATER, FERTILIZE, BOTH]),
        vol.Optional(ATTR_WHEN): cv.datetime,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_DEVICE_ID): _IDS,
        vol.Optional(ATTR_AREA_ID): _IDS,
        vol.Optional(ATTR_FLOOR_ID): _IDS,
        vol.Optional(ATTR_LABEL_ID): _IDS,
    }
)


def _managers(hass: HomeAssistant) -> list[PlantCareManager]:
    return [
        entry.runtime_data
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
    ]


def resolve_plants(
    hass: HomeAssistant, call: ServiceCall
) -> dict[PlantCareManager, list[str]]:
    """Map the call's target (entities, devices, areas, floors, labels) to plants."""
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    by_device: dict[str, tuple[PlantCareManager, str]] = {}
    for manager in _managers(hass):
        for sid in manager.plants:
            if device_id := manager.device_id(sid):
                by_device[device_id] = (manager, sid)

    devices = set(call.data.get(ATTR_DEVICE_ID, []))
    for entity_id in call.data.get(ATTR_ENTITY_ID, []):
        if (entry := ent_reg.async_get(entity_id)) and entry.device_id:
            devices.add(entry.device_id)

    areas = set(call.data.get(ATTR_AREA_ID, []))
    floors = set(call.data.get(ATTR_FLOOR_ID, []))
    if floors:
        areas |= {a.id for a in ar.async_get(hass).async_list_areas() if a.floor_id in floors}
    labels = set(call.data.get(ATTR_LABEL_ID, []))

    for device_id in by_device:
        device = dev_reg.async_get(device_id)
        if device is None:
            continue
        if device.area_id in areas or labels & device.labels:
            devices.add(device_id)

    result: dict[PlantCareManager, list[str]] = {}
    for device_id in devices:
        if device_id in by_device:
            manager, sid = by_device[device_id]
            result.setdefault(manager, []).append(sid)
    return result


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Plant Care actions."""

    async def log_care(call: ServiceCall) -> None:
        targets = resolve_plants(hass, call)
        if not targets:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_plants"
            )
        kind = call.data[ATTR_KIND]
        kinds = list(KINDS) if kind == BOTH else [kind]
        for manager, plant_ids in targets.items():
            manager.async_log(plant_ids, kinds, call.data.get(ATTR_WHEN))

    async def refresh_species(call: ServiceCall) -> None:
        for manager in _managers(hass):
            await manager.async_refresh_species(force=True)

    hass.services.async_register(DOMAIN, SERVICE_LOG_CARE, log_care, LOG_CARE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REFRESH_SPECIES, refresh_species)
