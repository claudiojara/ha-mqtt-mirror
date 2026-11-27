<div align="center">

<img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/hero.webp" alt="Two homes, one blue and one green, with the same lamp on, linked by an arc of data" width="760">

# 🪞 MQTT Mirror

**See and control entities of one Home Assistant from another one, over MQTT.**

[![Tests](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml/badge.svg)](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/claudiojara/ha-mqtt-mirror?color=41BDF5)](https://github.com/claudiojara/ha-mqtt-mirror/releases)
[![HACS](https://img.shields.io/badge/HACS-custom%20repository-orange)](#-installation)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.1%2B-41BDF5?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![License](https://img.shields.io/github/license/claudiojara/ha-mqtt-mirror?color=blue)](LICENSE)

[Quick start](#-quick-start) · [Configuration](#-configuration) · [Reference](#-reference) · [Español](README.es.md)

</div>

---

## 💡 What is it?

You have **two homes, each with its own Home Assistant**. MQTT Mirror runs on one of them (the 🟦 **source**) and
publishes the entities you pick. The other one (the 🟩 **receiving** side) sees them as normal devices: same names,
colors, icons and units. Turn on a mirrored light, and the real light in the other home turns on.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/overview.en.png" width="611" alt="Home A runs MQTT Mirror and its Mosquitto; a bridge over a VPN links it to Home B's Mosquitto, where the mirrored entities appear in Home Assistant; commands travel back the same way"></p>

Nothing is installed on the receiving side except a few lines of Mosquitto bridge config: it uses the standard
[MQTT integration](https://www.home-assistant.io/integrations/mqtt/) you already have.

## ✅ What can be mirrored

| | Entity | On the other side you can… |
|:-:|---|---|
| 💡 | `light` | turn on/off, brightness, color (hs, xy, rgb, rgbw, rgbww), color temperature, effects |
| 🔌 | `switch`, `input_boolean` | turn on/off |
| 🪟 | `cover` | open, close, stop, set position (only what the real cover supports) |
| 🎬 | `scene` | activate it |
| 🔘 | `button`, `input_button`, `script` | press / run it |
| 🌡️ | `sensor`, `binary_sensor` | see the value, with its device class and unit |
| 📍 | `device_tracker` | see where it is |

**Also:**

- 🔄 Publishes everything on startup and every time MQTT reconnects, so mirrors never wait for a state change.
- 🏷️ Optional prefix: `light.kitchen` appears as `light.beach_house_kitchen`, so it never clashes with your own.
- 📴 If the bridge drops or the source Home Assistant shuts down, mirrors turn **unavailable** instead of showing old
  states.
- 🔒 The other side can only control the entities you mirrored. Anything else is ignored.
- 🧹 `mqtt_mirror.unpublish_all` removes everything from the broker for a clean uninstall.

## 🔍 How it works

**Turning on a mirrored light, step by step:**

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/light-sequence.en.png" width="784" alt="Sequence: you turn on the mirrored light in Home B, the command crosses the bridge, MQTT Mirror checks the entity is mirrored, turns on the real light, and the new state travels back"></p>

<details>
<summary><b>How the mirrors appear (discovery)</b></summary>

MQTT Mirror publishes a discovery config under its own prefix. The bridge renames that prefix to `homeassistant/` on the receiving broker, and the MQTT integration there creates the entity with your `entity_id_prefix`.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/discovery.en.png" width="784" alt="Discovery: MQTT Mirror publishes the config under its own prefix, the bridge renames it to homeassistant/, and the MQTT integration creates the prefixed entity"></p>

</details>

<details>
<summary><b>When is a mirror available?</b></summary>

A mirror is available only while the bridge is connected **and** the source Home Assistant is running, so you never act on a stale state.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/availability.en.png" width="784" alt="States: available after startup or reconnect; unavailable if the bridge drops or the source stops; removed when the entity is deleted or unpublish_all runs"></p>

</details>

## 🚀 Quick start

The usual case: two **Home Assistant OS** installations, each with the official **Mosquitto broker** add-on and the
MQTT integration already working. These steps set up **one direction** (Home A shares, Home B sees and controls). To
also share from Home B, add [Both directions](#-both-directions) afterwards.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/quick-start.en.png" width="784" alt="Quick start: 1 bridge user and 2 MQTT Mirror on Home A, 3 bridge and 4 check on Home B"></p>

> [!IMPORTANT]
> The receiving Home Assistant must reach the source broker on port 1883. Connect the two homes with a VPN such as
> **Tailscale** or **WireGuard**. Never open port 1883 to the internet.

### 1. 🟦 Source broker: create a user for the bridge

In the Mosquitto add-on → **Configuration**, add a login and restart the add-on:

```yaml
logins:
  - username: bridge_user
    password: a-long-random-password
```

### 2. 🟦 Source Home Assistant: install MQTT Mirror

Install it (see [Installation](#-installation)), then add to `configuration.yaml`:

```yaml
mqtt_mirror:
  base_topic: beach_house
  entity_id_prefix: beach_house_
  extra_availability:
    - topic: bridge/beach_house/connected
      payload_available: "1"
      payload_not_available: "0"
  include:
    entities:
      - light.living_room
      - cover.bedroom_blinds
```

Check the configuration (*Developer tools → Check configuration*) and restart Home Assistant.

### 3. 🟩 Receiving broker: add the bridge

In the Mosquitto add-on → **Configuration**, turn on custom config files:

```yaml
customize:
  active: true
  folder: mosquitto
```

Create `/share/mosquitto/bridge-beach-house.conf` (with the File editor or Samba add-on):

```conf
connection beach_house
# address of the source broker on your VPN
address 100.64.0.10:1883
remote_clientid bridge_beach_house
remote_username bridge_user
remote_password a-long-random-password
try_private true
cleansession false
notifications true
notifications_local_only true
notification_topic bridge/beach_house/connected

# states in, commands out
topic beach_house/# both 1
# discovery: remote beach_house_discovery/... -> local homeassistant/...
topic # in 1 homeassistant/ beach_house_discovery/
```

Restart the add-on. Its log should say `Connecting bridge beach_house`.

> [!WARNING]
> Mosquitto does not accept comments at the end of a line: every `#` goes on its own line.

### 4. 🟩 Receiving Home Assistant: check

Go to *Settings → Devices & services → MQTT*. The mirrored devices are there, and their entity ids start with
`beach_house_`. Turn one on: the real one turns on. 🎉

> [!TIP]
> Need a status light for the link? Add an MQTT `binary_sensor` with `state_topic: bridge/beach_house/connected`,
> `payload_on: "1"`, `payload_off: "0"` and `device_class: connectivity`.

## 📦 Installation

**HACS** (called *Marketplace* in recent Home Assistant versions):

1. Open the menu **⋮ → Custom repositories**.
2. Add `https://github.com/claudiojara/ha-mqtt-mirror` with the type **Integration**.
3. Install **MQTT Mirror** and restart Home Assistant.

**Manual:** copy `custom_components/mqtt_mirror` into the `custom_components` folder of your configuration and restart.

> [!NOTE]
> MQTT Mirror is configured in YAML only, and only on the 🟦 **source** Home Assistant.

> [!IMPORTANT]
> **Upgrading from 1.0.** Since 1.1 the discovery topics include the home's prefix
> (`<disc>/<component>/<unique_id_prefix>/<object_id>/config`), so two homes or another integration can never
> publish on the same topic. On its first start after the upgrade, MQTT Mirror moves the 1.0 topics by itself, once:
> the mirrors on the other side keep their entity ids, registry entries, names, areas and devices. Upgrade while the
> bridge is connected and the receiving Home Assistant is running. Nothing changes in the bridge config. See
> [Upgrading from 1.0](#upgrading-from-10) for the details.

## 🔧 Configuration

| Option | Default | What it does |
|---|---|---|
| `base_topic` | *required* | Root of the MQTT topics, e.g. `beach_house`. |
| `entity_id_prefix` | `""` | Prefix for entity ids on the other side (`light.beach_house_living_room`). Lowercase letters, digits and `_`. |
| `include` / `exclude` | — | Which entities to mirror. Standard Home Assistant filter: `domains`, `entities`, `entity_globs`. |
| `extra_availability` | `[]` | Topics the mirrors depend on, e.g. the bridge status. Each item: `topic`, `payload_available` (default `online`), `payload_not_available` (default `offline`). All must be available. |
| `discovery_prefix` | `<base_topic>_discovery` | Where discovery is published. The bridge renames it to `homeassistant/`. Use `homeassistant` if both sides share one broker. |
| `unique_id_prefix` | `base_topic` | Prefix for unique ids and device identifiers, and the node id level of the discovery topics (characters other than letters, digits, `_` and `-` become `_`). |
| `publish_attributes` | `false` | Also publish each attribute on its own topic (like `mqtt_statestream`). |
| `publish_timestamps` | `false` | Also publish `last_updated` and `last_changed`. |

> [!NOTE]
> Sensors and binary sensors **without a device class** are only mirrored when listed one by one under
> `include: entities`, so a broad filter does not flood the other side with diagnostic sensors.

> [!WARNING]
> If `include` and `exclude` are both empty, **every supported entity is mirrored**. Always list what you want to
> share.

<details>
<summary><b>Full example</b></summary>

```yaml
mqtt_mirror:
  base_topic: beach_house                   # topics: beach_house/<domain>/<object_id>/...
  discovery_prefix: beach_house_discovery   # default: <base_topic>_discovery
  unique_id_prefix: beach_house             # default: base_topic ("/" replaced by "_")
  entity_id_prefix: beach_house_            # light.living_room -> light.beach_house_living_room
  publish_attributes: false
  publish_timestamps: false
  extra_availability:                       # topics as seen by the RECEIVING Home Assistant
    - topic: bridge/beach_house/connected   # Mosquitto bridge notification topic
      payload_available: "1"
      payload_not_available: "0"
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

</details>

## 🔁 Both directions

Commands already travel both ways: from Home B you control what Home A shares. To **also share entities from Home B
to Home A**, install MQTT Mirror on Home B too, with its own `base_topic`, and add two lines to the same bridge. Nothing
changes on Home A.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/both-directions.en.png" width="553" alt="Both directions: Home A and Home B each run MQTT Mirror with their own base_topic, linked by one bridge that works both ways"></p>

1. 🟩 On Home B, add to the bridge file (it already runs there):

   ```conf
   # Home B's entities, shared with Home A
   topic city_flat/# both 1
   # discovery: local city_flat_discovery/... -> remote homeassistant/...
   topic # out 1 city_flat_discovery/ homeassistant/
   ```

   and change `notifications_local_only` to `false`. The bridge then also publishes its state on Home A's broker,
   with `0` as its last will, so Home A knows when the link drops.
2. 🟩 On Home B, configure MQTT Mirror like on Home A, with `base_topic: city_flat`, `entity_id_prefix: city_flat_` and
   the same `extra_availability` topic (`bridge/beach_house/connected`, which now also exists on Home A's broker).
3. Restart the Mosquitto add-on and Home Assistant on Home B. The entities appear on Home A.

## ✅ Do and ❌ don't

| | One direction | Both directions |
|---|---|---|
| MQTT Mirror installed on | the home that shares | both homes |
| Bridge (on one of the brokers) | `<a>/#` both · discovery `in` | the same, plus `<b>/#` both · discovery `out` |
| `notifications_local_only` | `true` | `false` (each home needs the link state) |
| Who can control what | the other home controls what you share | each home controls what the other shares |

**✅ Do**

- Link the homes through a VPN (Tailscale, WireGuard) and give the bridge its own MQTT user.
- Give each home its own `base_topic` and `entity_id_prefix`.
- List exactly what you share under `include: entities`.
- Add the bridge state topic to `extra_availability`, so a broken link shows mirrors as unavailable.
- Call `mqtt_mirror.unpublish_all` **before** removing the bridge or uninstalling.

**❌ Don't**

- Don't open port 1883 (or 8883) to the internet.
- Don't leave `include` and `exclude` empty: that mirrors every supported entity.
- Don't bridge `zigbee2mqtt/#` or the whole `homeassistant/#`: each home keeps its own devices and discovery.
- Don't mirror the mirrors (entities that already carry the other home's prefix): commands would cross the bridge twice.
- Don't use `homeassistant/status` for availability unless the birth message is retained (see Reference).
- Don't put comments at the end of a line in Mosquitto files.
- Don't give an `input_button` and a `script` the same name: both become `button.<prefix><name>`.
- With Tailscale, don't tag the device that opens the bridge if the other broker is shared from another tailnet.

## 🔐 Security

The bridge logs in to the **source** broker (🟦 Home A) with `bridge_user`. Whoever has that password can use it
outside the bridge too, so know what it can reach:

- **Without an ACL, `bridge_user` can read and publish any topic** on the source broker, not only the mirror's:
  `zigbee2mqtt/#`, the rest of `homeassistant/#`, everything. MQTT Mirror's own check (it only obeys commands for
  the entities it mirrors) does not help there, because those messages never go through it. Only share the
  password with a home you trust.
- **The official Mosquitto add-on 7.x does not enforce ACLs today**: an `acl_file` loads but never denies anything
  ([home-assistant/app-mosquitto#5](https://github.com/home-assistant/app-mosquitto/issues/5); a fix is open in
  [#6](https://github.com/home-assistant/app-mosquitto/pull/6)). With that add-on you can't narrow `bridge_user` yet.
- **Until then**, keep port 1883 off the internet, link the homes over a VPN, and use the VPN's access rules
  (for example [Tailscale ACLs](https://tailscale.com/kb/1018/acls)) so that only the device that opens the bridge
  can reach the source broker on 1883. That limits who can connect, not what the password can do.

Where ACLs do work (Mosquitto outside the add-on, or the add-on once the fix ships), this is all the bridge needs
on the source broker. It was checked against Mosquitto 2.1 with the bridge from this README: everything in
[Quick start](#-quick-start) and [Both directions](#-both-directions) keeps working, while `zigbee2mqtt/#`,
`homeassistant/status` and other homes' discovery are denied.

```conf
user bridge_user
# one direction: Home A's states and commands, and its discovery
topic readwrite beach_house/#
topic read beach_house_discovery/#
# both directions only: Home B's states and commands, its discovery and the bridge state
topic readwrite city_flat/#
topic write homeassistant/+/city_flat/#
topic write bridge/beach_house/connected
```

> [!IMPORTANT]
> Once an `acl_file` is active, **any user without rules is denied everything**. Add rules for Home A's own users
> too (Home Assistant, Zigbee2MQTT…), or they lose access. The `city_flat` in `homeassistant/+/city_flat/#` is
> Home B's `unique_id_prefix`, which defaults to its `base_topic`.

## 🧹 Uninstall

1. 🟦 With the bridge still connected, call the action `mqtt_mirror.unpublish_all` on the source. The mirrors
   disappear from the other side and nothing is left on the broker.
2. 🟦 Remove the `mqtt_mirror:` block, uninstall the integration and restart.
3. 🟩 Delete the bridge file and restart the Mosquitto add-on.

## 📚 Reference

<details>
<summary><b>MQTT topics</b></summary>

With `base_topic: beach_house` (`<base>`) and the default discovery prefix (`<disc>` = `beach_house_discovery`):

| Topic | Direction | Retained | Content |
|---|---|---|---|
| `<disc>/<component>/<node_id>/<object_id>/config` | out | yes | Discovery config. `<node_id>` is `unique_id_prefix` (`beach_house`). `input_boolean`, `input_button` and `script` use `<domain>_<object_id>` as the last level: `<disc>/button/beach_house/script_goodnight/config`. |
| `<base>/<domain>/<object_id>/state` | out | yes | State; a JSON object for lights (`state`, `brightness`, `color_mode`, `color`, `color_temp` in kelvin, `effect`). |
| `<base>/<domain>/<object_id>/attributes` | out | yes | All attributes as JSON (not for lights, scenes and buttons). |
| `<base>/<domain>/<object_id>/availability` | out | yes | `online` / `offline`. |
| `<base>/cover/<object_id>/position` | out | yes | Current position, 0–100. |
| `<base>/<domain>/<object_id>/set` | in | no | Commands: JSON for lights; `on`/`off` for switches and `input_boolean`; `PRESS` for buttons and scripts; `on` for scenes; `OPEN`/`CLOSE`/`STOP` for covers. |
| `<base>/cover/<object_id>/set_position` | in | no | Target position, 0–100. |

MQTT Mirror subscribes to `<base>/+/+/set` and `<base>/cover/+/set_position`.

For example, `light.living_room` is discovered on `beach_house_discovery/light/beach_house/living_room/config`, which
the bridge delivers as `homeassistant/light/beach_house/living_room/config`. Its state goes to
`beach_house/light/living_room/state`.

</details>

<details>
<summary><b>Upgrading from 1.0</b></summary>

<a id="upgrading-from-10"></a>

1.0 published discovery on `<disc>/<component>/<object_id>/config` (and `<disc>/<component>/<domain>/<object_id>/config`
for `input_boolean`, `input_button` and `script`). 1.1 adds the home's node id:
`<disc>/<component>/<node_id>/<object_id>/config`, with `<domain>_<object_id>` for those three domains. State and
command topics, unique ids and entity ids do not change, and the bridge lines use `#`, so they need no change.

On the first start of 1.1, MQTT Mirror looks for retained 1.0 discovery configs on its broker. If it finds none (a
fresh install), it publishes nothing on the old topics. For each one it finds:

- **Mirrors with a device** (most lights, sensors and covers): it sends `{"migrate_discovery": true}` to the old topic,
  Home Assistant's own [discovery migration](https://www.home-assistant.io/integrations/mqtt/#migration-from-single-component-to-device-based-discovery).
  The other side unloads the mirror but keeps its registry entry and device. After a short pause it publishes the new
  config, which loads the same entity again, and then clears the old topic.
- **Mirrors without a device** (scenes, scripts, helpers): Home Assistant only migrates entities with a device, so the
  old topic is cleared first. The other side removes the mirror and, a few seconds later, the new config brings it back
  from the deleted registry entry with the same registry id, entity id and user settings (name, icon, area, labels,
  hidden or disabled).

The migration is remembered in `.storage/mqtt_mirror.migration` and never runs again. During those few seconds the
mirrors on the other side disappear and come back, as when the source restarts.

- Keep the bridge connected during the first start of 1.1. If a mirror is missing afterwards, or the receiving
  Home Assistant logs that a unique ID is already used, an old config is still retained on the receiving broker:
  publish an empty retained message to its old topic there (`homeassistant/<component>/<object_id>/config`) and
  restart the receiving Home Assistant. The mirror comes back with its entity id and settings.
- To go back to 1.0, first run `mqtt_mirror.unpublish_all` on 1.1, then downgrade, and delete
  `.storage/mqtt_mirror.migration` so a later upgrade migrates again.

</details>

<details>
<summary><b>Actions (services)</b></summary>

| Action | What it does |
|---|---|
| `mqtt_mirror.unpublish_all` | Clears every retained message the integration published (discovery first, so the other side removes the mirrors cleanly) and pauses publishing until a restart or `republish_all`. Returns `{"cleared_topics": <n>}`. |
| `mqtt_mirror.republish_all` | Publishes discovery and state for every included entity again and resumes publishing. |

</details>

<details>
<summary><b>Bridge with TLS, or a standalone Mosquitto</b></summary>

On a standalone Mosquitto, put the bridge file in `/etc/mosquitto/conf.d/`. To connect over TLS (port 8883), change
the address and add a CA file:

```conf
address beach-house.example.com:8883
bridge_cafile /etc/ssl/certs/ca-certificates.crt
```

With `notifications_local_only`, the bridge publishes `1`/`0` on `bridge/beach_house/connected` on the receiving
broker only. That is what `extra_availability` listens to. Together with MQTT Mirror publishing `offline` on a
graceful shutdown, this covers both the bridge going down and the source Home Assistant stopping.

</details>

<details>
<summary><b>Why not use <code>homeassistant/status</code> for availability?</b></summary>

Home Assistant publishes its birth message (`online`) **without the retain flag** by default. If you bridge it and
list it in `extra_availability`, the mirrors stay unavailable after the bridge reconnects, until the source Home
Assistant restarts. Only use it if you set the source's MQTT birth message to retained (MQTT integration → Configure →
MQTT options → Birth message → Retain), and bridge it with:

```conf
topic status in 1 bridge/beach_house/ homeassistant/
```

</details>

<details>
<summary><b>Tailscale: the bridge does not connect</b></summary>

A **tagged** Tailscale device cannot reach a machine shared from another tailnet. If the source broker is shared with
you from another tailnet, the receiving Home Assistant has to be a user-owned device (without tags) in yours.

</details>

<details>
<summary><b>Coming from mqtt_discoverystream</b></summary>

MQTT Mirror started from the idea behind
[mqtt_discoverystream](https://github.com/koying/mqtt_discoverystream_ha), but is a separate implementation that
fixes the problems found mirroring real devices between two homes:

- **Colors were ignored**: it never published `color_mode`, so the receiving light discarded every color.
- **Color temperature was lost**: the value was sent under a key the light does not read.
- **rgbw colors were scaled by brightness**: `(10,20,30,40)` arrived as `(8,16,24,31)`.
- **Nothing appeared after installing**: an entity was published only after its state changed.

It also adds covers with position, scenes, extra availability topics, offline on shutdown, clean removal with
`unpublish_all`, removal of deleted entities and prefixed device identifiers.

To migrate: rename `mqtt_discoverystream:` to `mqtt_mirror:`, `discovery_topic` to `discovery_prefix`,
`unique_prefix` to `unique_id_prefix`, and drop `publish_discovery` (discovery is always on). Light commands now
arrive on `<base>/light/<object_id>/set`.

</details>

<details>
<summary><b>Development and tests</b></summary>

The tests run end to end inside a real Home Assistant: source entities are published, a fake bridge replays the
messages the way Mosquitto would deliver them, the official MQTT integration creates the mirrors, and the tests check
colors, availability and the service calls that commands produce on the source.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/python -m pytest -q

uvx ruff@0.8.4 check --line-length 120 --select E,F,W,B custom_components tests
uvx ruff@0.8.4 format --line-length 120 custom_components tests
```

The diagrams are PNGs, because the GitHub mobile app and the HACS viewer do not render Mermaid. Their Mermaid
sources are in `docs/diagrams/*.mmd`: edit one and run `python3 scripts/diagrams.py` to render it again.

</details>

## 📜 License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for credits: inspired by koying/mqtt_discoverystream_ha (no code
from it is included), with option names following Home Assistant's `mqtt_statestream`.
