"""Fixtures for Plant Care tests."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.plant_care.const import (
    CONF_FERTILIZE_INTERVAL,
    CONF_SPECIES,
    CONF_SPECIES_DISPLAY,
    CONF_TAG_IDS,
    CONF_WATER_INTERVAL,
    DOMAIN,
    SUBENTRY_PLANT,
)

TAG_ALOE = "57caed8b-aloe"
TAG_ALOE_2 = "aloe-second"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components/."""


def plant_subentry(
    name: str,
    tag_ids: list[str] | None = None,
    species: str | None = None,
    water: int = 7,
    fertilize: int = 28,
) -> ConfigSubentryData:
    return ConfigSubentryData(
        subentry_type=SUBENTRY_PLANT,
        title=name,
        unique_id=None,
        data={
            CONF_TAG_IDS: tag_ids or [],
            CONF_SPECIES: species,
            CONF_SPECIES_DISPLAY: species.capitalize() if species else None,
            CONF_WATER_INTERVAL: water,
            CONF_FERTILIZE_INTERVAL: fertilize,
        },
    )


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Plant Care",
        options={CONF_WATER_INTERVAL: 7, CONF_FERTILIZE_INTERVAL: 28},
        subentries_data=[
            plant_subentry("Aloe", tag_ids=[TAG_ALOE, TAG_ALOE_2], water=21),
            plant_subentry("Monstera", species="monstera deliciosa"),
        ],
    )


@pytest.fixture
def openplantbook(hass: HomeAssistant) -> dict[str, Any]:
    """Fake the openplantbook integration's search/get actions."""
    calls: dict[str, Any] = {"get": 0}

    async def search(call: ServiceCall) -> dict[str, Any]:
        if "monstera" in call.data["alias"]:
            return {"monstera deliciosa": "Monstera deliciosa"}
        return {}

    async def get(call: ServiceCall) -> dict[str, Any]:
        calls["get"] += 1
        return {
            "pid": call.data["species"],
            "display_pid": "Monstera deliciosa",
            "min_temp": 12,
            "max_temp": 32,
            "image_url": "https://example.com/monstera.jpg",
            "common_names": [{"name": "Fensterblatt", "language_code": "en"}],
        }

    hass.services.async_register(
        "openplantbook", "search", search, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        "openplantbook", "get", get, supports_response=SupportsResponse.ONLY
    )
    return calls


@pytest.fixture
async def setup(hass: HomeAssistant, entry: MockConfigEntry, openplantbook) -> MockConfigEntry:
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.states.async_set("tag.plant_aloe", "unknown", {"tag_id": TAG_ALOE})
    hass.states.async_set("tag.plant_aloe_2", "unknown", {"tag_id": TAG_ALOE_2})
    hass.states.async_set("tag.plant_new", "unknown", {"tag_id": "new-tag"})
    hass.states.async_set("tag.plant_new_2", "unknown", {"tag_id": "new-tag-2"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
