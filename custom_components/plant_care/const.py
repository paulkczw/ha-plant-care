"""Constants for Plant Care."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "plant_care"
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SENSOR]

SUBENTRY_PLANT = "plant"

CONF_TAG_IDS = "tag_ids"
CONF_AREA_ID = "area_id"
CONF_SPECIES = "species"
CONF_SPECIES_DISPLAY = "species_display"
CONF_WATER_INTERVAL = "water_interval"
CONF_FERTILIZE_INTERVAL = "fertilize_interval"

DEFAULT_WATER_INTERVAL = 7
DEFAULT_FERTILIZE_INTERVAL = 28

WATER = "water"
FERTILIZE = "fertilize"
BOTH = "both"
KINDS = (WATER, FERTILIZE)

INTERVAL_KEYS = {WATER: CONF_WATER_INTERVAL, FERTILIZE: CONF_FERTILIZE_INTERVAL}

EVENT_TAG_SCANNED = "tag_scanned"
EVENT_PLANT_SCANNED = "plant_care_scanned"

OPENPLANTBOOK = "openplantbook"
SPECIES_MAX_AGE = timedelta(days=30)

STORAGE_VERSION = 1

# (platform, key) of every per-plant entity, used to expose entity ids on scan
PLANT_ENTITY_KEYS = (
    (Platform.SENSOR, "last_watered"),
    (Platform.SENSOR, "last_fertilized"),
    (Platform.SENSOR, "next_watering"),
    (Platform.SENSOR, "next_fertilizing"),
    (Platform.SENSOR, "species"),
    (Platform.BINARY_SENSOR, "needs_water"),
    (Platform.BINARY_SENSOR, "needs_fertilizer"),
    (Platform.BUTTON, "water"),
    (Platform.BUTTON, "fertilize"),
    (Platform.NUMBER, "water_interval"),
    (Platform.NUMBER, "fertilize_interval"),
)
