"""Plant photo: uploaded photo, else the OpenPlantBook picture."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PlantCareConfigEntry
from .entity import PlantEntity
from .manager import PlantCareManager, photo_path


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PlantCareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up photo entities."""
    manager = entry.runtime_data
    for sid in manager.plants:
        async_add_entities([PlantPhoto(manager, sid)], config_subentry_id=sid)


class PlantPhoto(PlantEntity, ImageEntity):
    """Photo of the plant."""

    _attr_content_type = "image/jpeg"

    def __init__(self, manager: PlantCareManager, plant_id: str) -> None:
        PlantEntity.__init__(self, manager, plant_id, "photo")
        ImageEntity.__init__(self, manager.hass)
        self._source = self._current_source()
        self._attr_image_last_updated = dt_util.utcnow() if self._source else None

    def _current_source(self) -> str | None:
        plant = self.plant
        if plant is None:
            return None
        if plant.photo:
            return plant.photo
        info = self.manager.species_info(plant.species) or {}
        return info.get("image_url")

    @property
    def image_url(self) -> str | None:
        """OpenPlantBook picture when there is no own photo."""
        plant = self.plant
        if plant is None or plant.photo:
            return None
        return self._source

    async def async_image(self) -> bytes | None:
        """Return the photo bytes."""
        plant = self.plant
        if plant is not None and plant.photo:
            path = photo_path(self.hass, plant.photo)
            return await self.hass.async_add_executor_job(
                lambda: path.read_bytes() if path.exists() else None
            )
        return await super().async_image()

    @callback
    def _handle_update(self) -> None:
        source = self._current_source()
        if source != self._source:
            self._source = source
            self._cached_image = None
            self._attr_content_type = "image/jpeg"
            self._attr_image_last_updated = dt_util.utcnow() if source else None
        self.async_write_ha_state()

    @property
    def image_last_updated(self) -> datetime | None:
        return self._attr_image_last_updated
