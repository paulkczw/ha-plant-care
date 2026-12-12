"""Tests for english ids, photos and the current plant select."""

from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.plant_care.const import DOMAIN, SUBENTRY_PLANT

from .conftest import TAG_ALOE

FILE_ID = "00000000-0000-0000-0000-000000000001"


@contextmanager
def _uploaded(tmp_path: Path, size=(3000, 2000), data: bytes | None = None):
    src = tmp_path / "upload"
    if data is None:
        buf = BytesIO()
        Image.new("RGB", size, "green").save(buf, "PNG")
        data = buf.getvalue()
    src.write_bytes(data)

    @contextmanager
    def fake(hass, file_id):
        assert file_id == FILE_ID
        yield src

    with patch("custom_components.plant_care.config_flow.process_uploaded_file", fake):
        yield


async def _add_plant(hass: HomeAssistant, entry: MockConfigEntry, step: dict) -> dict:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_PLANT), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], step)
    if result["type"] is FlowResultType.FORM and result["step_id"] == "care":
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"water_interval": 7, "fertilize_interval": 28}
        )
    await hass.async_block_till_done()
    return result


async def test_english_ids_in_german(hass: HomeAssistant, entry: MockConfigEntry, openplantbook) -> None:
    hass.config.language = "de"
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await _add_plant(hass, entry, {"name": "Bogenhanf", "object_id": "snake_plant"})
    assert result["type"] is FlowResultType.CREATE_ENTRY

    for eid in (
        "sensor.snake_plant_last_watered",
        "binary_sensor.snake_plant_needs_water",
        "button.snake_plant_watered",
        "number.snake_plant_water_interval",
        "image.snake_plant_photo",
        "sensor.plant_care_plants_need_water",
        "select.plant_care_plant",
    ):
        assert hass.states.get(eid), eid


async def test_flow_validation(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    result = await hass.config_entries.subentries.async_init(
        (setup.entry_id, SUBENTRY_PLANT), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Aloe", "object_id": "Bad Id"}
    )
    assert result["errors"] == {"name": "name_in_use", "object_id": "invalid_object_id"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Aloe 2", "object_id": "monstera"}
    )
    assert result["errors"] == {"object_id": "object_id_in_use"}


async def test_change_object_id_renames(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    sid = next(s for s, sub in setup.subentries.items() if sub.title == "Aloe")
    result = await setup.start_subentry_reconfigure_flow(hass, sid)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Aloe", "object_id": "aloe_vera", "tag": ["tag.plant_aloe"]}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"water_interval": 21, "fertilize_interval": 28}
    )
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    assert reg.async_get("sensor.aloe_last_watered") is None
    assert reg.async_get("sensor.aloe_vera_last_watered")
    assert hass.states.get("button.aloe_vera_watered")


async def test_photo_upload(
    hass: HomeAssistant,
    setup: MockConfigEntry,
    tmp_path: Path,
    hass_client: ClientSessionGenerator,
) -> None:
    with _uploaded(tmp_path):
        result = await _add_plant(hass, setup, {"name": "Gummibaum", "object_id": "rubber_tree", "photo": FILE_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in setup.subentries.values() if s.title == "Gummibaum")
    photo = Path(hass.config.path("plant_care", sub.data["photo"]))
    with Image.open(photo) as img:
        assert max(img.size) == 1024

    state = hass.states.get("image.rubber_tree_photo")
    assert state.state != "unknown"
    client = await hass_client()
    resp = await client.get(state.attributes["entity_picture"])
    assert resp.status == 200
    assert await resp.read() == photo.read_bytes()

    # remove photo -> file deleted
    result = await setup.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Gummibaum", "object_id": "rubber_tree", "remove_photo": True}
    )
    assert result["step_id"] == "care", result
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"water_interval": 7, "fertilize_interval": 28}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert next(s for s in setup.subentries.values() if s.title == "Gummibaum").data["photo"] is None
    assert not photo.exists()
    assert hass.states.get("image.rubber_tree_photo").state == "unknown"


async def test_invalid_photo(hass: HomeAssistant, setup: MockConfigEntry, tmp_path: Path) -> None:
    with _uploaded(tmp_path, data=b"not an image"):
        result = await _add_plant(hass, setup, {"name": "Kaputt", "photo": FILE_ID})
    assert result["errors"] == {"photo": "invalid_photo"}


async def test_current_plant_select(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    state = hass.states.get("select.plant_care_plant")
    assert state.attributes["options"] == ["Aloe", "Monstera"]
    assert state.state == "unknown"

    hass.bus.async_fire("tag_scanned", {"tag_id": TAG_ALOE})
    await hass.async_block_till_done()
    state = hass.states.get("select.plant_care_plant")
    assert state.state == "Aloe"
    assert state.attributes["entities"]["water_interval"] == "number.aloe_water_interval"
    assert state.attributes["object_id"] == "aloe"

    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.plant_care_plant", "option": "Monstera"}, blocking=True,
    )
    state = hass.states.get("select.plant_care_plant")
    assert state.state == "Monstera"
    assert state.attributes["entities"]["photo"] == "image.monstera_photo"
    # OpenPlantBook picture is used without an own photo
    assert hass.states.get("image.monstera_photo").state != "unknown"


async def test_stale_entities_removed(hass: HomeAssistant, entry: MockConfigEntry, openplantbook) -> None:
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    sid = next(iter(entry.subentries))
    stale = reg.async_get_or_create(
        "button", DOMAIN, f"{sid}_water", config_entry=entry,
        config_subentry_id=sid, suggested_object_id="aloe_gegossen",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get(stale.entity_id) is None
    assert reg.async_get("button.aloe_watered")
