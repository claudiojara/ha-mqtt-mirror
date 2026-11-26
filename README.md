# MQTT Mirror

[![Tests](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml/badge.svg)](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml)

A Home Assistant custom integration that **mirrors selected entities of one Home Assistant into another over MQTT
discovery**, and executes the commands that come back.

Typical setup: two homes, each with its own Home Assistant and Mosquitto broker, linked by a
[Mosquitto bridge](#mosquitto-bridge-example). MQTT Mirror runs on the source home and publishes the entities you
include; the other Home Assistant sees them as regular MQTT devices and entities (with the right names, colors, device
classes and units), and when you switch a mirrored light on, the real light on the source home turns on.

```
Home A (source)                                   Home B (receiving)
Home Assistant + mqtt_mirror                      Home Assistant + MQTT integration
        │  beach_house/...                                ▲  beach_house/...
        │  beach_house_discovery/...                      │  homeassistant/...
        ▼                                                 │
Mosquitto  ◄═══════════════  bridge  ═══════════════►  Mosquitto
           state + discovery ──►        ◄── commands
```

## Features

- **Lights** with correct color modes: `hs`, `xy`, `rgb`, `rgbw`, `rgbww`, `color_temp` (in kelvin, with the real
  min/max range), `brightness`, `white`, effects, flash and transition.
- **Switches** and `input_boolean` (as MQTT switches).
- **Sensors** (device class, unit, state class) and **binary sensors**.
- **Covers** with state, position, open/close/stop and set position, exposing only the features the source supports.
- **Scenes**: activating the mirrored scene runs the scene on the source.
- **Buttons**, `input_button` and **scripts** (as MQTT buttons).
- **Device trackers**.
- Devices are mirrored too (manufacturer, model, name), with prefixed identifiers so they never merge with the
  receiving side's own devices.
- **Publishes everything on startup and on every MQTT reconnect**, not only after a state change.
- **Entity id prefix**: `light.kitchen` shows up as `light.beach_house_kitchen` on the other side.
- **Extra availability topics** (e.g. the bridge connection state): if the bridge drops, mirrors become
  *unavailable* instead of showing stale states.
- **Offline on shutdown**: when the source Home Assistant stops gracefully, every mirror is marked unavailable.
- An entity that disappears from the source disappears from the other side.
- **`unpublish_all`** service for a clean removal (no retained leftovers on the broker).
- **Commands only for included entities**: the other side can never control anything you did not mirror. Invalid
  payloads are logged and ignored.

## Quick start: two homes with the Mosquitto add-on

The most common setup: two Home Assistant OS installations, each with the official **Mosquitto broker** add-on and the
MQTT integration already working. "Source" is the home whose entities you want to see; "receiving" is the home where
they should appear.

1. **Network.** The receiving Home Assistant must reach the source broker (port 1883, or 8883 with TLS). Use a VPN such
   as Tailscale or WireGuard; never expose 1883 to the internet. With Tailscale, note that a **tagged** device cannot
   reach a machine shared from another tailnet: the receiving Home Assistant has to be a user-owned device there.
2. **Source broker: a user for the bridge.** In the source Mosquitto add-on configuration, add a login under
   `logins` (e.g. `bridge_user` with a long random password) and restart the add-on.
3. **Source Home Assistant: MQTT Mirror.** Install it (see [Installation](#installation)), add an `mqtt_mirror:` block
   to `configuration.yaml` (see [Configuration](#configuration)), check the configuration and restart.
4. **Receiving broker: the bridge.** In the receiving Mosquitto add-on configuration set
   `customize: {active: true, folder: mosquitto}`, create `/share/mosquitto/bridge-beach-house.conf` with the
   [bridge example](#mosquitto-bridge-example) (use the source address, user and password from step 2) and restart
   the add-on. Its log should show `Connecting bridge beach_house`, and the source broker's log
   `New bridge connected ... as <remote_clientid>`.
5. **Check.** The mirrored entities appear on the receiving Home Assistant under *Settings → Devices & services →
   MQTT*, with the `entity_id_prefix` you chose. Switching one of them on should switch the real one on.

To remove everything cleanly: call `mqtt_mirror.unpublish_all` on the source while the bridge is still connected, then
remove the YAML block, uninstall, and delete the bridge file.

## Installation

### HACS / Marketplace (custom repository)

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/claudiojara/ha-mqtt-mirror` with category **Integration**.
3. Install **MQTT Mirror** and restart Home Assistant.

### Manual

Copy `custom_components/mqtt_mirror` into the `custom_components` folder of your configuration and restart.

The [MQTT integration](https://www.home-assistant.io/integrations/mqtt/) must be set up on both sides. MQTT Mirror is
configured in YAML only (`configuration.yaml`), on the **source** Home Assistant.

## Configuration

Minimal:

```yaml
mqtt_mirror:
  base_topic: beach_house
  include:
    entities:
      - light.living_room
```

Full example:

```yaml
mqtt_mirror:
  base_topic: beach_house                   # state/command topics: beach_house/<domain>/<object_id>/...
  discovery_prefix: beach_house_discovery   # default: <base_topic>_discovery
  unique_id_prefix: beach_house             # default: base_topic ("/" replaced by "_")
  entity_id_prefix: beach_house_            # light.living_room -> light.beach_house_living_room on the other side
  publish_attributes: false
  publish_timestamps: false
  extra_availability:                       # topics as seen by the RECEIVING Home Assistant
    - topic: bridge/beach_house/connected   # Mosquitto bridge notification topic
      payload_available: "1"
      payload_not_available: "0"
    # - topic: bridge/beach_house/status    # only if the source HA's birth message is RETAINED (see below)
  include:
    domains:
      - scene
    entities:
      - light.living_room
      - light.porch
      - cover.bedroom_blinds
      - binary_sensor.front_door
      - sensor.outdoor_temperature
  exclude:
    entities:
      - scene.debug
```

### Options

| Option | Default | Description |
|---|---|---|
| `base_topic` | *(required)* | Root of the state, availability and command topics, e.g. `beach_house`. |
| `discovery_prefix` | `<base_topic>_discovery` | Where discovery configs are published. A bridge remaps it to `homeassistant/` on the receiving side. Set it to `homeassistant` if both Home Assistants share one broker. |
| `unique_id_prefix` | `base_topic` (with `/` → `_`) | Prefix for the mirrors' `unique_id` (`beach_house_light.living_room`) and device identifiers. |
| `entity_id_prefix` | `""` | Prefix for the mirrors' entity ids on the receiving side. Lowercase letters, digits and `_`. |
| `publish_attributes` | `false` | Also publish every attribute on its own topic, `<base>/<domain>/<object_id>/<attribute>` (as `mqtt_statestream`). |
| `publish_timestamps` | `false` | Also publish `last_updated` and `last_changed` (as `mqtt_statestream`). |
| `extra_availability` | `[]` | Extra topics the mirrors depend on; each item has `topic`, `payload_available` (default `online`) and `payload_not_available` (default `offline`). All of them must be available (`availability_mode: all`). |
| `include` / `exclude` | — | Standard Home Assistant entity filter (`domains`, `entities`, `entity_globs`). |

Sensors and binary sensors without a device class are mirrored only when they are listed explicitly under `include`,
so a broad filter does not flood the other side with diagnostic sensors.

Supported domains: `light`, `switch`, `input_boolean`, `sensor`, `binary_sensor`, `cover`, `scene`, `button`,
`input_button`, `script`, `device_tracker`.

### Topics

With `base_topic: beach_house` (`<base>`) and the default discovery prefix (`<disc>` = `beach_house_discovery`):

| Topic | Direction | Retained | Content |
|---|---|---|---|
| `<disc>/<component>/<object_id>/config` | out | yes | Discovery config. `input_boolean`, `input_button` and `script` use `<disc>/<component>/<domain>/<object_id>/config`. |
| `<base>/<domain>/<object_id>/state` | out | yes | State; a JSON object for lights (`state`, `brightness`, `color_mode`, `color`, `color_temp` in kelvin, `effect`). |
| `<base>/<domain>/<object_id>/attributes` | out | yes | All attributes as JSON (not for lights, scenes and buttons). |
| `<base>/<domain>/<object_id>/availability` | out | yes | `online` / `offline`. |
| `<base>/cover/<object_id>/position` | out | yes | Current position, 0–100. |
| `<base>/<domain>/<object_id>/set` | in | no | Commands: JSON for lights; `on`/`off` for switches and `input_boolean`; `PRESS` for buttons and scripts; `on` for scenes; `OPEN`/`CLOSE`/`STOP` for covers. |
| `<base>/cover/<object_id>/set_position` | in | no | Target position, 0–100. |

MQTT Mirror subscribes to `<base>/+/+/set` and `<base>/cover/+/set_position`.

### Services

| Service | Description |
|---|---|
| `mqtt_mirror.unpublish_all` | Clears every retained message the integration published (discovery first, so the other side removes the mirrors cleanly) and pauses publishing until a restart or `republish_all`. Returns `{"cleared_topics": <n>}`. Use it before uninstalling. |
| `mqtt_mirror.republish_all` | Publishes discovery and state for every included entity again and resumes publishing. |

## Mosquitto bridge example

The bridge runs on the **receiving** home's broker and connects to the **source** home's broker. It forwards the
state topics in, the commands out, and remaps the discovery prefix to `homeassistant/` so the receiving Home
Assistant discovers the mirrors.

On the receiving broker: `/share/mosquitto/bridge-beach-house.conf` with the Home Assistant Mosquitto add-on (see the
[quick start](#quick-start-two-homes-with-the-mosquitto-add-on)), or `/etc/mosquitto/conf.d/` on a standalone Mosquitto:

```conf
connection beach_house
address beach-house.example.com:8883
remote_username bridge_user
remote_password change-me
bridge_cafile /etc/ssl/certs/ca-certificates.crt
try_private true
cleansession false
notifications true
notifications_local_only true
notification_topic bridge/beach_house/connected

# state in, commands out
topic beach_house/# both 1
# remote beach_house_discovery/# -> local homeassistant/#
topic # in 1 homeassistant/ beach_house_discovery/
# optional, see the note below: source HA birth/will (remote homeassistant/status -> local bridge/beach_house/status)
# topic status in 1 bridge/beach_house/ homeassistant/
```

With `notifications_local_only`, the bridge publishes `1`/`0` on `bridge/beach_house/connected` on the receiving
broker only, which is what the `extra_availability` example above listens to. Together with MQTT Mirror publishing
`offline` itself on a graceful shutdown, this covers the bridge going down and the source Home Assistant stopping.
When Home Assistant and Mosquitto run on the same host (the usual add-on setup), a crash of that host also takes the
bridge down.

**About the optional `homeassistant/status` line:** Home Assistant publishes its birth message (`online`) **without
the retain flag** by default. If you list the bridged status topic in `extra_availability` as it is, the mirrors stay
unavailable after the bridge (re)connects until the source Home Assistant restarts. Only use it if you set the source's
MQTT birth message to retained (MQTT integration → Configure → MQTT options → Birth message → Retain).

## Why not mqtt_discoverystream

MQTT Mirror started from the idea behind
[mqtt_discoverystream](https://github.com/koying/mqtt_discoverystream_ha), but is a separate implementation that
fixes the problems found mirroring real devices between two homes:

- **Colors were ignored**: it never published `color_mode`, so the MQTT JSON light on the receiving side discarded
  every color it received.
- **Color temperature was lost**: the value was sent under a key the light does not read.
- **rgbw colors were scaled by brightness**: without brightness support in discovery the receiving light folded
  brightness into the rgbw command, so `(10,20,30,40)` arrived as `(8,16,24,31)`.
- **Nothing appeared after installing**: an entity was published only after its state changed.

It also adds covers with position, scenes, extra availability topics, offline on shutdown, clean removal with
`unpublish_all`, removal of deleted entities and prefixed device identifiers.

Migrating from it: rename the `mqtt_discoverystream:` key to `mqtt_mirror:`, `discovery_topic` to
`discovery_prefix`, `unique_prefix` to `unique_id_prefix`, and drop `publish_discovery` (discovery is always on).
Light commands now arrive on `<base>/light/<object_id>/set`.

## Development and tests

The tests run end to end inside a real Home Assistant: source entities are published, a fake bridge replays the
messages the way Mosquitto would deliver them (remapping the discovery prefix to `homeassistant/`), the official MQTT
integration creates the mirrors, and the tests check colors, availability and the service calls that commands produce
on the source entities.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/python -m pytest -q

uvx ruff@0.8.4 check --line-length 120 --select E,F,W,B custom_components tests
uvx ruff@0.8.4 format --line-length 120 custom_components tests
```

## Credits and license

Licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for credits: inspired by
koying/mqtt_discoverystream_ha (no code from it is included), and option names following Home Assistant's
`mqtt_statestream` integration.

[Resumen en español](README.es.md)
