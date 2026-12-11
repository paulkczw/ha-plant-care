"""Tests for Plant Care."""

from __future__ import annotations

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.plant_care.const import DOMAIN, EVENT_PLANT_SCANNED, SUBENTRY_PLANT

from .conftest import TAG_ALOE, TAG_ALOE_2


def plant_device(hass: HomeAssistant, entry: MockConfigEntry, name: str) -> dr.DeviceEntry:
    sid = next(s for s, sub in entry.subentries.items() if sub.title == name)
    return dr.async_get(hass).async_get_device(identifiers={(DOMAIN, sid)})


async def test_hub_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"water_interval": 5, "fertilize_interval": 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {"water_interval": 5, "fertilize_interval": 30}


async def test_entities_created(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    assert hass.states.get("sensor.aloe_last_watered").state == STATE_UNKNOWN
    assert hass.states.get("binary_sensor.aloe_needs_water").state == STATE_UNKNOWN
    assert hass.states.get("number.aloe_watering_interval").state == "21"
    assert hass.states.get("button.aloe_watered")
    # species sensor only for plants with a species, filled from OpenPlantBook
    assert hass.states.get("sensor.aloe_species") is None
    species = hass.states.get("sensor.monstera_species")
    assert species.state == "Monstera deliciosa"
    assert species.attributes["min_temp"] == 12
    assert species.attributes["entity_picture"] == "https://example.com/monstera.jpg"
    assert species.attributes["common_names"] == ["Fensterblatt"]
    assert hass.states.get("sensor.plant_care_plants_needing_water").state == "0"


async def test_button_and_due(
    hass: HomeAssistant, setup: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to("2026-12-10 10:00:00+01:00")
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.monstera_watered"}, blocking=True
    )
    assert hass.states.get("sensor.monstera_last_watered").state == "2026-12-10T09:00:00+00:00"
    assert hass.states.get("sensor.monstera_next_watering").state == "2026-12-17"
    assert hass.states.get("binary_sensor.monstera_needs_water").state == STATE_OFF

    # due becomes on after midnight of the due day, without any other trigger
    freezer.move_to("2026-12-17 00:00:01+01:00")
    async_fire_time_changed(hass, dt_util.now())
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.monstera_needs_water").state == STATE_ON
    due = hass.states.get("sensor.plant_care_plants_needing_water")
    assert due.state == "1"
    assert due.attributes["plants"] == ["Monstera"]
    assert due.attributes["overdue_days"] == {"Monstera": 0}


async def test_log_care_service_by_area(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    area = ar.async_get(hass).async_create("Wohnzimmer")
    dev_reg = dr.async_get(hass)
    for name in ("Aloe", "Monstera"):
        dev_reg.async_update_device(plant_device(hass, setup, name).id, area_id=area.id)

    await hass.services.async_call(
        DOMAIN, "log_care", {"kind": "both", "area_id": area.id}, blocking=True
    )
    for name in ("aloe", "monstera"):
        assert hass.states.get(f"sensor.{name}_last_watered").state != STATE_UNKNOWN
        assert hass.states.get(f"sensor.{name}_last_fertilized").state != STATE_UNKNOWN

    when = datetime(2026, 12, 1, 8, 0)
    await hass.services.async_call(
        DOMAIN,
        "log_care",
        {"kind": "water", "entity_id": "button.aloe_watered", "when": when},
        blocking=True,
    )
    # naive time is local
    assert hass.states.get("sensor.aloe_last_watered").state == "2026-12-01T07:00:00+00:00"

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "log_care", {"kind": "water", "entity_id": "tag.plant_aloe"}, blocking=True
        )


async def test_tag_scan(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    events = async_capture_events(hass, EVENT_PLANT_SCANNED)
    hass.bus.async_fire(
        "tag_scanned",
        {"tag_id": TAG_ALOE, "device_id": "phone"},
        context=Context(user_id="paul"),
    )
    hass.bus.async_fire("tag_scanned", {"tag_id": "other", "device_id": "phone"})
    hass.bus.async_fire("tag_scanned", {"tag_id": TAG_ALOE_2, "device_id": "phone"})
    await hass.async_block_till_done()

    assert len(events) == 2
    assert events[1].data["name"] == "Aloe"
    assert events[1].data["tag_id"] == TAG_ALOE_2
    assert events[0].data["name"] == "Aloe"
    assert events[0].data["scanned_by_device_id"] == "phone"
    assert events[0].context.user_id == "paul"

    scanned = hass.states.get("sensor.plant_care_last_scanned")
    assert scanned.state == "Aloe"
    assert scanned.attributes["tag_id"] == TAG_ALOE_2
    assert scanned.attributes["scanned_by_device_id"] == "phone"
    assert scanned.attributes["device_id"] == plant_device(hass, setup, "Aloe").id
    assert scanned.attributes["entities"]["last_watered"] == "sensor.aloe_last_watered"
    assert scanned.attributes["entities"]["water"] == "button.aloe_watered"


async def test_interval_number_no_reload(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.aloe_watered"}, blocking=True
    )
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.aloe_watering_interval", "value": 3},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("number.aloe_watering_interval").state == "3"
    expected = (dt_util.now().date() + timedelta(days=3)).isoformat()
    assert hass.states.get("sensor.aloe_next_watering").state == expected
    sub = next(s for s in setup.subentries.values() if s.title == "Aloe")
    assert sub.data["water_interval"] == 3


async def test_add_plant_with_species(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    result = await hass.config_entries.subentries.async_init(
        (setup.entry_id, SUBENTRY_PLANT), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    # tag of another plant is rejected
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Monstera 2", "tag": ["tag.plant_new", "tag.plant_aloe_2"]}
    )
    assert result["errors"] == {"tag": "tag_in_use"}

    area = ar.async_get(hass).async_create("Schlafzimmer")
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "name": "Monstera 2",
            "area_id": area.id,
            "tag": ["tag.plant_new", "tag.plant_new_2"],
            "species_search": "monstera",
        },
    )
    assert result["step_id"] == "species"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"species": "monstera deliciosa"}
    )
    assert result["step_id"] == "care"
    # prefilled from the existing Monstera
    defaults = {k.schema: k.default() for k in result["data_schema"].schema}
    assert defaults == {"water_interval": 7, "fertilize_interval": 28}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"water_interval": 9, "fertilize_interval": 28}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert hass.states.get("number.monstera_2_watering_interval").state == "9"
    assert hass.states.get("sensor.monstera_2_species").state == "Monstera deliciosa"
    assert plant_device(hass, setup, "Monstera 2").area_id == area.id
    for tag in ("new-tag", "new-tag-2"):
        hass.states.async_set("sensor.plant_care_last_scanned", "x")
        hass.bus.async_fire("tag_scanned", {"tag_id": tag})
        await hass.async_block_till_done()
        assert hass.states.get("sensor.plant_care_last_scanned").state == "Monstera 2"


async def test_rename_and_remove(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.aloe_watered"}, blocking=True
    )
    sid = next(s for s, sub in setup.subentries.items() if sub.title == "Aloe")

    # area changed on the device directly is shown in the flow and kept
    area = ar.async_get(hass).async_create("Bad")
    dev_reg = dr.async_get(hass)
    dev_reg.async_update_device(plant_device(hass, setup, "Aloe").id, area_id=area.id)

    result = await setup.start_subentry_reconfigure_flow(hass, sid)
    assert result["step_id"] == "reconfigure"
    suggested = {
        k.schema: (k.description or {}).get("suggested_value")
        for k in result["data_schema"].schema
    }
    assert suggested["area_id"] == area.id
    assert suggested["tag"] == ["tag.plant_aloe", "tag.plant_aloe_2"]
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Echte Aloe", "area_id": area.id, "tag": ["tag.plant_aloe"]}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"water_interval": 21, "fertilize_interval": 28}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    # entity ids stay, device name and care log follow
    assert plant_device(hass, setup, "Echte Aloe").name == "Echte Aloe"
    assert plant_device(hass, setup, "Echte Aloe").area_id == area.id
    # removed tag no longer opens the plant
    hass.bus.async_fire("tag_scanned", {"tag_id": TAG_ALOE_2})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.plant_care_last_scanned").state != "Echte Aloe"
    assert hass.states.get("sensor.aloe_last_watered").state != STATE_UNKNOWN

    assert hass.config_entries.async_remove_subentry(setup, sid)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get("sensor.aloe_last_watered") is None
    assert dr.async_get(hass).async_get_device(identifiers={(DOMAIN, sid)}) is None


async def test_care_log_survives_restart(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.aloe_watered"}, blocking=True
    )
    before = hass.states.get("sensor.aloe_last_watered").state
    assert await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.aloe_last_watered").state == before
