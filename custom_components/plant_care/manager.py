"""Runtime state of all plants of a Plant Care entry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_SPECIES,
    CONF_SPECIES_DISPLAY,
    CONF_AREA_ID,
    CONF_TAG_IDS,
    DOMAIN,
    EVENT_PLANT_SCANNED,
    EVENT_TAG_SCANNED,
    INTERVAL_KEYS,
    KINDS,
    OPENPLANTBOOK,
    PLANT_ENTITY_KEYS,
    SPECIES_MAX_AGE,
    STORAGE_VERSION,
    SUBENTRY_PLANT,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class Plant:
    """One plant, built from its config subentry plus stored care log."""

    plant_id: str
    name: str
    tag_ids: list[str]
    species: str | None
    species_display: str | None
    intervals: dict[str, int]
    last: dict[str, datetime | None]

    def next_due(self, kind: str) -> date | None:
        """Date the next care of this kind is due."""
        if (last := self.last[kind]) is None:
            return None
        return dt_util.as_local(last).date() + timedelta(days=self.intervals[kind])

    def days_overdue(self, kind: str) -> int | None:
        """Days past the due date (0 = due today, negative = not yet due)."""
        if (due := self.next_due(kind)) is None:
            return None
        return (dt_util.now().date() - due).days

    def is_due(self, kind: str) -> bool | None:
        """Whether care of this kind is due; None when never logged."""
        if (overdue := self.days_overdue(kind)) is None:
            return None
        return overdue >= 0


def _parse(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None


class PlantCareManager:
    """Holds plants, persists the care log and reacts to NFC tag scans."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal = f"{DOMAIN}_update_{entry.entry_id}"
        self.plants: dict[str, Plant] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._data: dict[str, Any] = {"plants": {}, "species": {}, "last_scan": None}
        self._unsubs: list = []

    async def async_setup(self) -> None:
        """Load stored data and start listening."""
        if stored := await self._store.async_load():
            self._data.update(stored)
        self.load_plants()
        self._unsubs.append(
            self.hass.bus.async_listen(EVENT_TAG_SCANNED, self._async_handle_tag)
        )
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._async_new_day, hour=0, minute=0, second=1
            )
        )

    @callback
    def async_shutdown(self) -> None:
        """Stop listening."""
        while self._unsubs:
            self._unsubs.pop()()

    @callback
    def load_plants(self) -> None:
        """(Re)build plants from the entry's subentries."""
        plants: dict[str, Plant] = {}
        for sid, sub in self.entry.subentries.items():
            if sub.subentry_type != SUBENTRY_PLANT:
                continue
            log = self._data["plants"].get(sid, {})
            plants[sid] = Plant(
                plant_id=sid,
                name=sub.title,
                tag_ids=list(sub.data.get(CONF_TAG_IDS) or []),
                species=sub.data.get(CONF_SPECIES),
                species_display=sub.data.get(CONF_SPECIES_DISPLAY),
                intervals={k: int(sub.data[INTERVAL_KEYS[k]]) for k in KINDS},
                last={k: _parse(log.get(k)) for k in KINDS},
            )
        removed = set(self._data["plants"]) - set(plants)
        for sid in removed:
            del self._data["plants"][sid]
        if removed:
            self._save()
        self.plants = plants

    def structure(self) -> dict[str, tuple]:
        """Fields that require entity re-creation when they change."""
        return {
            sid: (p.name, tuple(p.tag_ids), p.species, p.species_display)
            for sid, p in self.plants.items()
        }

    @callback
    def async_sync_areas(self) -> None:
        """Apply the area chosen in the plant flow to the plant device.

        Only a changed flow value is applied, so an area set later on the
        device itself is kept.
        """
        dev_reg = dr.async_get(self.hass)
        for sid, sub in self.entry.subentries.items():
            if sid not in self.plants or CONF_AREA_ID not in sub.data:
                continue
            area_id = sub.data[CONF_AREA_ID]
            log = self._data["plants"].setdefault(sid, {})
            if log.get("area_applied", "unset") == area_id:
                continue
            device = dev_reg.async_get_device(identifiers={(DOMAIN, sid)})
            if device is None:
                continue
            dev_reg.async_update_device(device.id, area_id=area_id)
            log["area_applied"] = area_id
            self._save()

    @callback
    def async_update(self) -> None:
        """Tell all entities to refresh."""
        async_dispatcher_send(self.hass, self.signal)

    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._data, 1)

    async def async_flush(self) -> None:
        """Write pending changes now."""
        await self._store.async_save(self._data)

    @callback
    def _async_new_day(self, _now: datetime) -> None:
        self.async_update()

    # ------------------------------------------------------------------ care

    @callback
    def async_log(
        self, plant_ids: list[str], kinds: list[str], when: datetime | None = None
    ) -> None:
        """Record care for plants."""
        when = dt_util.as_utc(when) if when else dt_util.utcnow()
        for sid in plant_ids:
            plant = self.plants[sid]
            log = self._data["plants"].setdefault(sid, {})
            for kind in kinds:
                plant.last[kind] = when
                log[kind] = when.isoformat()
        self._save()
        self.async_update()

    @callback
    def async_set_interval(self, plant_id: str, kind: str, days: int) -> None:
        """Change an interval; stored in the subentry so the flow shows it too."""
        sub = self.entry.subentries[plant_id]
        self.hass.config_entries.async_update_subentry(
            self.entry, sub, data={**sub.data, INTERVAL_KEYS[kind]: int(days)}
        )

    def due_plants(self, kind: str) -> list[Plant]:
        """Plants whose care of this kind is due, most overdue first."""
        due = [p for p in self.plants.values() if p.is_due(kind)]
        return sorted(due, key=lambda p: (-(p.days_overdue(kind) or 0), p.name))

    # ------------------------------------------------------------------ lookup

    def device_id(self, plant_id: str) -> str | None:
        """Device registry id of a plant."""
        device = dr.async_get(self.hass).async_get_device(
            identifiers={(DOMAIN, plant_id)}
        )
        return device.id if device else None

    def entity_ids(self, plant_id: str) -> dict[str, str]:
        """Entity ids of a plant keyed by entity key."""
        reg = er.async_get(self.hass)
        ids = {}
        for platform, key in PLANT_ENTITY_KEYS:
            if eid := reg.async_get_entity_id(platform, DOMAIN, f"{plant_id}_{key}"):
                ids[key] = eid
        return ids

    # ------------------------------------------------------------------ tags

    @property
    def last_scan(self) -> dict[str, Any] | None:
        """Data of the most recent plant tag scan."""
        return self._data["last_scan"]

    @callback
    def _async_handle_tag(self, event: Event) -> None:
        tag_id = event.data.get("tag_id")
        plant = next((p for p in self.plants.values() if tag_id in p.tag_ids), None)
        if plant is None:
            return
        scan = {
            "plant_id": plant.plant_id,
            "name": plant.name,
            "device_id": self.device_id(plant.plant_id),
            "tag_id": tag_id,
            "scanned_by_device_id": event.data.get("device_id"),
            "user_id": event.context.user_id,
            "scanned_at": dt_util.utcnow().isoformat(),
            "entities": self.entity_ids(plant.plant_id),
        }
        self._data["last_scan"] = scan
        self._save()
        self.hass.bus.async_fire(EVENT_PLANT_SCANNED, scan, context=event.context)
        self.async_update()

    # ------------------------------------------------------------------ species

    def species_info(self, species: str | None) -> dict[str, Any] | None:
        """Cached OpenPlantBook data of a species."""
        if not species or not (cached := self._data["species"].get(species)):
            return None
        return cached["data"]

    async def async_refresh_species(self, force: bool = False) -> None:
        """Fetch OpenPlantBook data through the openplantbook integration."""
        if not self.hass.services.has_service(OPENPLANTBOOK, "get"):
            return
        now = dt_util.utcnow()
        changed = False
        for species in {p.species for p in self.plants.values() if p.species}:
            cached = self._data["species"].get(species)
            if (
                cached
                and not force
                and now - (_parse(cached["fetched"]) or now) < SPECIES_MAX_AGE
            ):
                continue
            try:
                data = await self.hass.services.async_call(
                    OPENPLANTBOOK,
                    "get",
                    {"species": species},
                    blocking=True,
                    return_response=True,
                )
            except Exception as err:  # noqa: BLE001 - external integration, keep going
                _LOGGER.warning("OpenPlantBook lookup for %s failed: %s", species, err)
                continue
            if data:
                self._data["species"][species] = {
                    "fetched": now.isoformat(),
                    "data": dict(data),
                }
                changed = True
        if changed:
            self._save()
            self.async_update()
