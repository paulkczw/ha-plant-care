"""Config flow for Plant Care: one hub entry, one subentry per plant."""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.util import slugify
from homeassistant.helpers.selector import (
    AreaSelector,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    FileSelector,
    FileSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from .const import (
    CONF_FERTILIZE_INTERVAL,
    CONF_SPECIES,
    CONF_SPECIES_DISPLAY,
    CONF_AREA_ID,
    CONF_OBJECT_ID,
    CONF_PHOTO,
    CONF_TAG_IDS,
    CONF_WATER_INTERVAL,
    DEFAULT_FERTILIZE_INTERVAL,
    DEFAULT_WATER_INTERVAL,
    DOMAIN,
    OPENPLANTBOOK,
    PHOTO_MAX_SIZE,
    SUBENTRY_PLANT,
)
from .manager import photo_path

CONF_TAG = "tag"
CONF_SPECIES_SEARCH = "species_search"
CONF_REMOVE_PHOTO = "remove_photo"
OBJECT_ID_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
NO_SPECIES = "none"

DAYS = NumberSelector(
    NumberSelectorConfig(
        min=1, max=365, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="d"
    )
)


def _save_photo(hass: HomeAssistant, file_id: str) -> str:
    """Store an uploaded photo as a downscaled, upright JPEG; return its file name."""
    with process_uploaded_file(hass, file_id) as src, Image.open(src) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((PHOTO_MAX_SIZE, PHOTO_MAX_SIZE))
        name = f"{uuid4().hex}.jpg"
        dest = photo_path(hass, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, "JPEG", quality=85)
    return name


def _interval_schema(water: int, fertilize: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_WATER_INTERVAL, default=water): DAYS,
            vol.Required(CONF_FERTILIZE_INTERVAL, default=fertilize): DAYS,
        }
    )


class PlantCareConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the single Plant Care hub."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for default intervals."""
        if user_input is not None:
            return self.async_create_entry(
                title="Plant Care",
                data={},
                options={k: int(v) for k, v in user_input.items()},
            )
        return self.async_show_form(
            step_id="user",
            data_schema=_interval_schema(
                DEFAULT_WATER_INTERVAL, DEFAULT_FERTILIZE_INTERVAL
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options: default intervals for new plants."""
        return PlantCareOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Plants are subentries."""
        return {SUBENTRY_PLANT: PlantSubentryFlow}


class PlantCareOptionsFlow(OptionsFlow):
    """Default intervals for new plants."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit defaults."""
        if user_input is not None:
            return self.async_create_entry(data={k: int(v) for k, v in user_input.items()})
        opts = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=_interval_schema(
                opts.get(CONF_WATER_INTERVAL, DEFAULT_WATER_INTERVAL),
                opts.get(CONF_FERTILIZE_INTERVAL, DEFAULT_FERTILIZE_INTERVAL),
            ),
        )


class PlantSubentryFlow(ConfigSubentryFlow):
    """Add or reconfigure a plant."""

    def __init__(self) -> None:
        self._name = ""
        self._data: dict[str, Any] = {}
        self._species_results: dict[str, str] = {}

    @property
    def _reconfiguring(self) -> bool:
        return self.source == SOURCE_RECONFIGURE

    def _tag_entities_for(self, tag_ids: list[str]) -> list[str]:
        return [
            s.entity_id
            for s in self.hass.states.async_all("tag")
            if s.attributes.get("tag_id") in tag_ids
        ]

    def _others(self) -> list:
        own = self._get_reconfigure_subentry().subentry_id if self._reconfiguring else None
        return [
            sub for sid, sub in self._get_entry().subentries.items() if sid != own
        ]

    def _tag_in_use(self, tag_id: str) -> bool:
        return any(tag_id in (sub.data.get(CONF_TAG_IDS) or []) for sub in self._others())

    def _device_area(self) -> str | None:
        if not self._reconfiguring:
            return self._data.get(CONF_AREA_ID)
        device = dr.async_get(self.hass).async_get_device(
            identifiers={(DOMAIN, self._get_reconfigure_subentry().subentry_id)}
        )
        return device.area_id if device else self._data.get(CONF_AREA_ID)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Name, NFC tag and species search."""
        return await self._async_step_plant("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Rename, change tag, species or intervals."""
        if not self._data:
            sub = self._get_reconfigure_subentry()
            self._data = dict(sub.data)
            self._data.setdefault(CONF_OBJECT_ID, slugify(sub.title))
            self._name = sub.title
        return await self._async_step_plant("reconfigure", user_input)

    async def _async_step_plant(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._name = user_input[CONF_NAME].strip()
            if any(sub.title == self._name for sub in self._others()):
                errors[CONF_NAME] = "name_in_use"
            object_id = (
                (user_input.get(CONF_OBJECT_ID) or "").strip()
                or (self._data.get(CONF_OBJECT_ID) if self._reconfiguring else None)
                or slugify(self._name)
            )
            if not OBJECT_ID_RE.match(object_id):
                errors[CONF_OBJECT_ID] = "invalid_object_id"
            elif any(
                (sub.data.get(CONF_OBJECT_ID) or slugify(sub.title)) == object_id
                for sub in self._others()
            ):
                errors[CONF_OBJECT_ID] = "object_id_in_use"
            self._data[CONF_OBJECT_ID] = object_id
            self._data[CONF_AREA_ID] = user_input.get(CONF_AREA_ID)
            if user_input.get(CONF_REMOVE_PHOTO):
                self._data[CONF_PHOTO] = None
            if file_id := user_input.get(CONF_PHOTO):
                try:
                    self._data[CONF_PHOTO] = await self.hass.async_add_executor_job(
                        _save_photo, self.hass, file_id
                    )
                except (OSError, ValueError, UnidentifiedImageError):
                    errors[CONF_PHOTO] = "invalid_photo"
            self._species_results = {}
            tag_ids: list[str] = []
            for tag_entity in user_input.get(CONF_TAG) or []:
                state = self.hass.states.get(tag_entity)
                tag_id = state.attributes.get("tag_id") if state else None
                if not tag_id:
                    errors[CONF_TAG] = "invalid_tag"
                elif self._tag_in_use(tag_id):
                    errors[CONF_TAG] = "tag_in_use"
                elif tag_id not in tag_ids:
                    tag_ids.append(tag_id)
            self._data[CONF_TAG_IDS] = tag_ids

            if search := (user_input.get(CONF_SPECIES_SEARCH) or "").strip():
                if not self.hass.services.has_service(OPENPLANTBOOK, "search"):
                    errors[CONF_SPECIES_SEARCH] = "openplantbook_missing"
                elif not errors:
                    result = await self.hass.services.async_call(
                        OPENPLANTBOOK,
                        "search",
                        {"alias": search},
                        blocking=True,
                        return_response=True,
                    )
                    self._species_results = dict(result or {})
                    if not self._species_results:
                        errors[CONF_SPECIES_SEARCH] = "species_not_found"
            if not errors:
                if self._species_results:
                    return await self.async_step_species()
                return await self.async_step_care()

        fields: dict[Any, Any] = {
                vol.Required(CONF_NAME, default=self._name): TextSelector(),
                vol.Optional(
                    CONF_OBJECT_ID,
                    description={"suggested_value": self._data.get(CONF_OBJECT_ID)},
                ): TextSelector(),
                vol.Optional(
                    CONF_AREA_ID, description={"suggested_value": self._device_area()}
                ): AreaSelector(),
                vol.Optional(
                    CONF_TAG,
                    description={
                        "suggested_value": self._tag_entities_for(
                            self._data.get(CONF_TAG_IDS) or []
                        )
                    },
                ): EntitySelector(EntitySelectorConfig(domain="tag", multiple=True)),
                vol.Optional(CONF_SPECIES_SEARCH): TextSelector(),
                vol.Optional(CONF_PHOTO): FileSelector(FileSelectorConfig(accept="image/*")),
        }
        if self._data.get(CONF_PHOTO):
            fields[vol.Optional(CONF_REMOVE_PHOTO, default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={
                "species": self._data.get(CONF_SPECIES_DISPLAY) or "-"
            },
        )

    async def async_step_species(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick one OpenPlantBook result."""
        if user_input is not None:
            pid = user_input[CONF_SPECIES]
            if pid == NO_SPECIES:
                self._data[CONF_SPECIES] = None
                self._data[CONF_SPECIES_DISPLAY] = None
            else:
                self._data[CONF_SPECIES] = pid
                self._data[CONF_SPECIES_DISPLAY] = self._species_results.get(pid, pid)
            return await self.async_step_care()
        options = [
            SelectOptionDict(value=pid, label=name)
            for pid, name in self._species_results.items()
        ] + [SelectOptionDict(value=NO_SPECIES, label="-")]
        return self.async_show_form(
            step_id="species",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SPECIES, default=options[0]["value"]): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    def _default_intervals(self) -> tuple[int, int]:
        if CONF_WATER_INTERVAL in self._data:
            return self._data[CONF_WATER_INTERVAL], self._data[CONF_FERTILIZE_INTERVAL]
        entry = self._get_entry()
        species = self._data.get(CONF_SPECIES)
        if species:
            for sub in entry.subentries.values():
                if sub.data.get(CONF_SPECIES) == species:
                    return sub.data[CONF_WATER_INTERVAL], sub.data[CONF_FERTILIZE_INTERVAL]
        return (
            entry.options.get(CONF_WATER_INTERVAL, DEFAULT_WATER_INTERVAL),
            entry.options.get(CONF_FERTILIZE_INTERVAL, DEFAULT_FERTILIZE_INTERVAL),
        )

    async def async_step_care(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Intervals; prefilled from a plant of the same species."""
        if user_input is not None:
            self._data.update({k: int(v) for k, v in user_input.items()})
            data = {
                CONF_OBJECT_ID: self._data[CONF_OBJECT_ID],
                CONF_PHOTO: self._data.get(CONF_PHOTO),
                CONF_TAG_IDS: self._data.get(CONF_TAG_IDS) or [],
                CONF_AREA_ID: self._data.get(CONF_AREA_ID),
                CONF_SPECIES: self._data.get(CONF_SPECIES),
                CONF_SPECIES_DISPLAY: self._data.get(CONF_SPECIES_DISPLAY),
                CONF_WATER_INTERVAL: self._data[CONF_WATER_INTERVAL],
                CONF_FERTILIZE_INTERVAL: self._data[CONF_FERTILIZE_INTERVAL],
            }
            if self._reconfiguring:
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    title=self._name,
                    data=data,
                )
            return self.async_create_entry(title=self._name, data=data)
        water, fertilize = self._default_intervals()
        return self.async_show_form(
            step_id="care", data_schema=_interval_schema(water, fertilize)
        )
