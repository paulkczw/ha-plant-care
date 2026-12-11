# Plant Care

[![HACS][hacs-badge]][hacs-url]
[![License][license-badge]][license-url]

A Home Assistant custom integration to keep track of watering and fertilizing your house plants, with NFC tags and [OpenPlantBook](https://open.plantbook.io/) species data.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.][hacs-install-badge]][hacs-install-url]

Every plant is one entry in the UI. Adding, renaming or removing a plant creates, renames or removes its device and all its entities: no helpers, no per-plant automations.

## Features

- **English entity ids** regardless of the UI language, based on a per-plant *Entity ID* (e.g. `snake_plant`). Changing it renames all entities of the plant.
- **Own photo** per plant, uploaded in the plant form (downscaled to 1024 px); `image.<plant>_photo` falls back to the OpenPlantBook picture.
- **Current plant** `select.plant_care_plant`: set by NFC scans or dashboards; attribute `entities` holds the entity ids of the selected plant, so one popup serves all plants.
- **One device per plant** with:
  - `sensor.<plant>_last_watered` / `_last_fertilized` (timestamp)
  - `sensor.<plant>_next_watering` / `_next_fertilizing` (date, attribute `days_overdue`)
  - `binary_sensor.<plant>_needs_water` / `_needs_fertilizer` (on when due, updates at midnight)
  - `button.<plant>_watered` / `_fertilized` (log care now)
  - `number.<plant>_water_interval` / `_fertilize_interval` (days)
  - `image.<plant>_photo`
  - `sensor.<plant>_species` with OpenPlantBook ranges (temperature, humidity, soil moisture, light) and picture, when a species is set
- **Rooms**: pick a room when adding a plant; it becomes the area of the plant device, so area/floor filters, targets and dashboards work. Moving the device in the UI later is kept.
- **NFC tags**: link one or more tags to a plant. A scan updates `sensor.plant_care_last_scanned` (attributes: plant device, all its entity ids, scanning phone, user) and fires the event `plant_care_scanned`.
- **Summary sensors** `sensor.plant_care_plants_need_water` / `_fertilizer`: count, plus plant names and overdue days as attributes. One reminder automation covers all plants.
- **Similar plants**: when you add a plant of a species you already have, its intervals are prefilled from the existing one.
- **Action `plant_care.log_care`**: log water / fertilize / both for plants targeted by device, entity, area, floor or label, optionally backdated with `when`.

## Requirements

- Home Assistant 2026.2 or newer
- Optional: the [OpenPlantBook integration](https://github.com/Olen/home-assistant-openplantbook) for species search and data. Plant Care calls its `openplantbook.search` / `openplantbook.get` actions, so no extra API key is needed.

## Installation

HACS: click the button below (or add this repository as a custom repository, type *Integration*), install **Plant Care**, restart Home Assistant.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.][hacs-install-badge]][hacs-install-url]

Manual: copy `custom_components/plant_care` into your `config/custom_components/` and restart.

## Setup

1. **Settings → Devices & services → Add integration → Plant Care**, set the default intervals.

   [![Open your Home Assistant instance and start setting up Plant Care.][config-flow-badge]][config-flow-url]

2. On the Plant Care entry, **Add plant**: name, entity id, room, NFC tags (several allowed), species search, photo (all optional except the name), then intervals.
3. Rename or change a plant with the plant's **Reconfigure** menu; remove it with **Delete**. Entity ids stay the same on rename.

Changing an interval through its `number` entity also updates the plant's configuration.

## Examples

Open a dashboard popup on the phone that scanned the tag (Android):

```yaml
triggers:
  - trigger: event
    event_type: plant_care_scanned
actions:
  - action: notify.mobile_app_{{ device_attr(trigger.event.data.scanned_by_device_id, 'name') | slugify }}
    data:
      message: command_activity
      data:
        intent_action: android.intent.action.VIEW
        intent_uri: homeassistant://navigate/lovelace/plants#plant
```

The popup reads `sensor.plant_care_last_scanned` and its `entities` attribute to show and log the scanned plant.

Daily reminder:

```yaml
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: numeric_state
    entity_id: sensor.plant_care_plants_need_water
    above: 0
actions:
  - action: notify.mobile_app_phone
    data:
      title: Plants need water
      message: "{{ state_attr('sensor.plant_care_plants_need_water', 'plants') | join(', ') }}"
```

Water all plants in the living room:

```yaml
action: plant_care.log_care
target:
  area_id: living_room
data:
  kind: water
```

## Development

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv -r requirements_test.txt
.venv/bin/python -m pytest
```

[hacs-badge]: https://img.shields.io/badge/HACS-Custom-41BDF5.svg
[hacs-url]: https://hacs.xyz/
[license-badge]: https://img.shields.io/badge/license-EUPL--1.2-blue
[license-url]: https://github.com/paulkczw/ha-plant-care/blob/main/LICENSE
[hacs-install-badge]: https://my.home-assistant.io/badges/hacs_repository.svg
[hacs-install-url]: https://my.home-assistant.io/redirect/hacs_repository/?owner=paulkczw&repository=ha-plant-care&category=integration
[config-flow-badge]: https://my.home-assistant.io/badges/config_flow_start.svg
[config-flow-url]: https://my.home-assistant.io/redirect/config_flow_start/?domain=plant_care
