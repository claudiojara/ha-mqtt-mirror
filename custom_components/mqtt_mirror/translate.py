"""Pure translation between Home Assistant states/services and MQTT discovery/state/command payloads.

Nothing here touches hass, so it can be unit-tested on its own; the mirror uses it both to publish and to execute the
commands that come back.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

from homeassistant.components.cover import CoverEntityFeature
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_EFFECT_LIST,
    ATTR_FLASH,
    ATTR_HS_COLOR,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    ATTR_WHITE,
    ATTR_XY_COLOR,
    ColorMode,
    LightEntityFeature,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_FRIENDLY_NAME,
    ATTR_ICON,
    ATTR_SUPPORTED_FEATURES,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.helpers.json import JSONEncoder

from .config import MirrorConfig
from .const import (
    DISCOVERY_COMPONENT,
    LEAF_ATTRIBUTES,
    LEAF_AVAILABILITY,
    LEAF_POSITION,
    LEAF_SET,
    LEAF_SET_POSITION,
    LEAF_STATE,
    PAYLOAD_CLOSE,
    PAYLOAD_OFFLINE,
    PAYLOAD_ONLINE,
    PAYLOAD_OPEN,
    PAYLOAD_PRESS,
    PAYLOAD_STOP,
)

ATTR_STATE_CLASS = "state_class"
ATTR_CURRENT_POSITION = "current_position"

# Components whose discovery config reads a plain state topic and a JSON attributes topic
_STATEFUL = frozenset({"sensor", "binary_sensor", "switch", "device_tracker", "cover"})
# Components with no state on the receiving side: only availability is published
_STATELESS = frozenset({"button", "scene"})


@dataclass(frozen=True, slots=True)
class EntityMeta:
    """Registry data of the source entity (defaults when the entity is not in the registry)."""

    name: str | None = None  # registry name or original_name
    in_registry: bool = False
    device: dict[str, Any] | None = None  # manufacturer, model, name, sw_version, identifiers


def dumps(value: Any) -> str:
    return json.dumps(value, cls=JSONEncoder)


def split_entity_id(entity_id: str) -> tuple[str, str]:
    domain, object_id = entity_id.split(".", 1)
    return domain, object_id


def entity_topic(cfg: MirrorConfig, entity_id: str, leaf: str) -> str:
    """<base_topic>/<domain>/<object_id>/<leaf>"""
    domain, object_id = split_entity_id(entity_id)
    return f"{cfg.base_topic}/{domain}/{object_id}/{leaf}"


def discovery_node_id(cfg: MirrorConfig) -> str:
    """The node id level of every discovery topic: unique_id_prefix with the characters MQTT discovery rejects
    replaced by "_"."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", cfg.unique_id_prefix)


def discovery_topic(cfg: MirrorConfig, entity_id: str) -> str | None:
    """Where the discovery config of an entity goes, or None when its domain is not mirrored.

    <discovery_prefix>/<component>/<node_id>/<object>/config. The node id (the home's unique_id_prefix) keeps two
    homes, or another integration, from ever sharing a topic. Domains that map onto another component prefix the
    object with their own name, so input_boolean.x becomes switch/<node_id>/input_boolean_x/config and can never
    collide with switch.x.
    """
    domain, object_id = split_entity_id(entity_id)
    component = DISCOVERY_COMPONENT.get(domain)
    if component is None:
        return None
    obj = object_id if component == domain else f"{domain}_{object_id}"
    return f"{cfg.discovery_prefix}/{component}/{discovery_node_id(cfg)}/{obj}/config"


def legacy_discovery_topic(cfg: MirrorConfig, entity_id: str) -> str | None:
    """The discovery topic 1.0.x used: <discovery_prefix>/<component>/[<domain>/]<object_id>/config."""
    domain, object_id = split_entity_id(entity_id)
    component = DISCOVERY_COMPONENT.get(domain)
    if component is None:
        return None
    node = "" if component == domain else f"{domain}/"
    return f"{cfg.discovery_prefix}/{component}/{node}{object_id}/config"


def is_available(state_value: str | None) -> bool:
    return state_value not in (STATE_UNAVAILABLE, STATE_UNKNOWN, None)


# --------------------------------------------------------------------------- discovery


def build_discovery(entity_id: str, attributes: dict[str, Any], cfg: MirrorConfig, meta: EntityMeta) -> dict | None:
    """Discovery config for one entity, or None when it is not mirrored."""
    domain, object_id = split_entity_id(entity_id)
    component = DISCOVERY_COMPONENT.get(domain)
    if component is None:
        return None
    if (
        domain in ("sensor", "binary_sensor")
        and entity_id not in cfg.explicit_entities
        and ATTR_DEVICE_CLASS not in attributes
    ):
        # A broad filter (domains, globs) would otherwise flood the other side with every diagnostic sensor; sensors
        # without a device class are mirrored only when they are listed one by one under include: entities.
        return None

    def topic(leaf: str) -> str:
        return entity_topic(cfg, entity_id, leaf)

    config: dict[str, Any] = {"uniq_id": f"{cfg.unique_id_prefix}_{entity_id}"}
    if cfg.entity_id_prefix:
        config["def_ent_id"] = f"{component}.{cfg.entity_id_prefix}{object_id}"
    config.update(_availability(cfg, topic(LEAF_AVAILABILITY)))
    if ATTR_ICON in attributes:
        config["ic"] = attributes[ATTR_ICON]

    if component in _STATEFUL:
        config["stat_t"] = topic(LEAF_STATE)
        config["json_attr_t"] = topic(LEAF_ATTRIBUTES)
        if ATTR_DEVICE_CLASS in attributes:
            config["dev_cla"] = attributes[ATTR_DEVICE_CLASS]

    match component:
        case "sensor":
            if ATTR_UNIT_OF_MEASUREMENT in attributes:
                config["unit_of_meas"] = attributes[ATTR_UNIT_OF_MEASUREMENT]
            if ATTR_STATE_CLASS in attributes:
                config["stat_cla"] = attributes[ATTR_STATE_CLASS]
        case "binary_sensor":
            config |= {"pl_on": STATE_ON, "pl_off": STATE_OFF}
        case "switch":
            config |= {"pl_on": STATE_ON, "pl_off": STATE_OFF, "cmd_t": topic(LEAF_SET)}
        case "button":
            config |= {"cmd_t": topic(LEAF_SET), "pl_prs": PAYLOAD_PRESS}
        case "scene":
            config |= {"cmd_t": topic(LEAF_SET), "pl_on": STATE_ON}
        case "light":
            config.update(_light_discovery(topic, attributes))
        case "cover":
            config.update(_cover_discovery(topic, attributes))

    config.update(_naming(entity_id, attributes, cfg, meta))
    return config


def _availability(cfg: MirrorConfig, own_topic: str) -> dict[str, Any]:
    if not cfg.extra_availability:
        return {"avty_t": own_topic}
    entries = [{"t": own_topic, "pl_avail": PAYLOAD_ONLINE, "pl_not_avail": PAYLOAD_OFFLINE}]
    entries += [
        {"t": a.topic, "pl_avail": a.payload_available, "pl_not_avail": a.payload_not_available}
        for a in cfg.extra_availability
    ]
    return {"avty": entries, "avty_mode": "all"}


def _light_discovery(topic, attributes: dict[str, Any]) -> dict[str, Any]:
    config: dict[str, Any] = {"schema": "json", "stat_t": topic(LEAF_STATE), "cmd_t": topic(LEAF_SET)}
    modes = [str(m) for m in (attributes.get(ATTR_SUPPORTED_COLOR_MODES) or [])]
    if modes:
        config["sup_clrm"] = modes
    if any(m != ColorMode.ONOFF for m in modes):
        # Without brightness support the MQTT JSON light folds brightness into rgb/rgbw/rgbww before sending the
        # command, so (10,20,30,40) at brightness 200 would reach the source light as (8,16,24,31).
        config["brightness"] = True
    if ColorMode.COLOR_TEMP in modes:
        config["color_temp_kelvin"] = True
        for attr, key in ((ATTR_MIN_COLOR_TEMP_KELVIN, "min_kelvin"), (ATTR_MAX_COLOR_TEMP_KELVIN, "max_kelvin")):
            if attributes.get(attr):
                config[key] = attributes[attr]
    if attributes.get(ATTR_EFFECT_LIST):
        config["effect"] = True
        config["fx_list"] = list(attributes[ATTR_EFFECT_LIST])
    features = int(attributes.get(ATTR_SUPPORTED_FEATURES) or 0)
    if features & LightEntityFeature.FLASH:
        config["flash"] = True
    if features & LightEntityFeature.TRANSITION:
        config["transition"] = True
    return config


def _cover_discovery(topic, attributes: dict[str, Any]) -> dict[str, Any]:
    features = int(attributes.get(ATTR_SUPPORTED_FEATURES) or 0)

    def payload_if(feature: CoverEntityFeature, payload: str) -> str | None:
        return payload if features & feature else None  # None hides the button on the other side

    config: dict[str, Any] = {
        "cmd_t": topic(LEAF_SET),
        "pl_open": payload_if(CoverEntityFeature.OPEN, PAYLOAD_OPEN),
        "pl_cls": payload_if(CoverEntityFeature.CLOSE, PAYLOAD_CLOSE),
        "pl_stop": payload_if(CoverEntityFeature.STOP, PAYLOAD_STOP),
    }
    settable = bool(features & CoverEntityFeature.SET_POSITION)
    if settable or ATTR_CURRENT_POSITION in attributes:
        config["pos_t"] = topic(LEAF_POSITION)
    if settable:
        config["set_pos_t"] = topic(LEAF_SET_POSITION)
    return config


def _naming(entity_id: str, attributes: dict, cfg: MirrorConfig, meta: EntityMeta) -> dict[str, Any]:
    out: dict[str, Any] = {}
    fallback_name = split_entity_id(entity_id)[1].replace("_", " ").title()
    if meta.device:
        dev = {
            short: meta.device[long]
            for long, short in (("manufacturer", "mf"), ("model", "mdl"), ("name", "name"), ("sw_version", "sw"))
            if meta.device.get(long)
        }
        # Prefixed identifiers: the receiving HA must never merge these with its own devices.
        ids = [f"{cfg.unique_id_prefix}_{i}" for i in meta.device.get("identifiers", [])]
        dev["ids"] = ids or [f"{cfg.unique_id_prefix}_{entity_id}"]
        out["dev"] = dev
    if not meta.in_registry:
        out["name"] = attributes.get(ATTR_FRIENDLY_NAME, fallback_name)
    elif meta.name:
        out["name"] = meta.name
    elif meta.device:
        out["name"] = None  # the entity takes the device name
    else:
        out["name"] = fallback_name
    return out


# --------------------------------------------------------------------------- state


def build_state_messages(entity_id: str, state: str, attributes: dict[str, Any]) -> list[tuple[str, str]]:
    """(topic leaf, payload) pairs to publish for one state, availability always last."""
    component = DISCOVERY_COMPONENT.get(split_entity_id(entity_id)[0])
    # A button or scene that was never pressed/activated has the state "unknown" (its state is the time of the last
    # use), but it can be used: only "unavailable" makes it unavailable on the other side.
    never_used = component in _STATELESS and state == STATE_UNKNOWN
    if not is_available(state) and not never_used:
        return [(LEAF_AVAILABILITY, PAYLOAD_OFFLINE)]
    out: list[tuple[str, str]] = []
    if component == "light":
        out.append((LEAF_STATE, dumps(light_state_payload(state, attributes))))
    elif component not in _STATELESS:
        out.append((LEAF_STATE, state))
        if component == "cover" and attributes.get(ATTR_CURRENT_POSITION) is not None:
            out.append((LEAF_POSITION, str(attributes[ATTR_CURRENT_POSITION])))
        out.append((LEAF_ATTRIBUTES, dumps(dict(attributes))))
    out.append((LEAF_AVAILABILITY, PAYLOAD_ONLINE))
    return out


# color mode -> (source attribute, keys of the JSON "color" object in the same order)
_COLOR_FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
    ColorMode.HS: (ATTR_HS_COLOR, ("h", "s")),
    ColorMode.XY: (ATTR_XY_COLOR, ("x", "y")),
    ColorMode.RGB: (ATTR_RGB_COLOR, ("r", "g", "b")),
    ColorMode.RGBW: (ATTR_RGBW_COLOR, ("r", "g", "b", "w")),
    ColorMode.RGBWW: (ATTR_RGBWW_COLOR, ("r", "g", "b", "c", "w")),
}
_MODES_WITHOUT_COLOR = frozenset({ColorMode.BRIGHTNESS, ColorMode.ONOFF, ColorMode.WHITE, ColorMode.UNKNOWN})


def light_state_payload(state: str, attributes: dict[str, Any]) -> dict[str, Any]:
    """JSON-schema light state, including color_mode so the other side shows the right color."""
    payload: dict[str, Any] = {"state": "ON" if state == STATE_ON else "OFF"}
    if state != STATE_ON:
        return payload
    for attr in (ATTR_BRIGHTNESS, ATTR_EFFECT):
        if attributes.get(attr) is not None:
            payload[attr] = attributes[attr]
    mode = str(attributes.get(ATTR_COLOR_MODE) or "")
    if not mode:
        return payload
    if mode == ColorMode.COLOR_TEMP:
        if attributes.get(ATTR_COLOR_TEMP_KELVIN) is None:
            return payload
        payload["color_temp"] = attributes[ATTR_COLOR_TEMP_KELVIN]
    elif mode in _COLOR_FIELDS:
        attr, keys = _COLOR_FIELDS[mode]
        if not attributes.get(attr):
            return payload  # mode without its color attribute: say nothing rather than something wrong
        payload["color"] = dict(zip(keys, attributes[attr], strict=True))
    elif mode not in _MODES_WITHOUT_COLOR:
        return payload
    if mode != ColorMode.UNKNOWN:
        payload["color_mode"] = mode
    return payload


# --------------------------------------------------------------------------- commands


@dataclass(frozen=True, slots=True)
class ServiceCall:
    domain: str
    service: str
    data: dict[str, Any]


_COVER_SERVICES = {PAYLOAD_OPEN: "open_cover", PAYLOAD_CLOSE: "close_cover", PAYLOAD_STOP: "stop_cover"}


def command_to_service(entity_id: str, leaf: str, payload: str) -> ServiceCall:
    """Translate a command received on <base_topic>/<domain>/<object_id>/<leaf> into a service call.

    Raises ValueError for anything unexpected; the caller logs it and does nothing.
    """
    domain = split_entity_id(entity_id)[0]
    target = {ATTR_ENTITY_ID: entity_id}
    if leaf == LEAF_SET_POSITION and domain == "cover":
        return _cover_position(entity_id, payload)
    if leaf != LEAF_SET:
        raise ValueError(f"unsupported command topic leaf {leaf!r} for {entity_id}")
    if domain == "light":
        return _light_command(entity_id, payload)
    call: ServiceCall | None = None
    if domain in ("switch", "input_boolean"):
        service = {STATE_ON: "turn_on", STATE_OFF: "turn_off"}.get(payload)
        call = ServiceCall(domain, service, target) if service else None
    elif domain in ("button", "input_button") and payload == PAYLOAD_PRESS:
        call = ServiceCall(domain, "press", target)
    elif domain == "script" and payload in (PAYLOAD_PRESS, entity_id):
        call = ServiceCall("script", "turn_on", target)
    elif domain == "scene" and payload == STATE_ON:
        call = ServiceCall("scene", "turn_on", target)
    elif domain == "cover" and payload in _COVER_SERVICES:
        call = ServiceCall("cover", _COVER_SERVICES[payload], target)
    if call is None:
        raise ValueError(f"unsupported payload {payload!r} on {leaf} for {entity_id}")
    return call


def _cover_position(entity_id: str, payload: str) -> ServiceCall:
    position = int(float(payload))
    if not 0 <= position <= 100:
        raise ValueError(f"position out of range: {payload!r}")
    return ServiceCall("cover", "set_cover_position", {ATTR_ENTITY_ID: entity_id, "position": position})


# keys of the JSON "color" object -> service attribute; the most specific match wins
_COLOR_COMMANDS: tuple[tuple[tuple[str, ...], str, type], ...] = (
    (("h", "s"), ATTR_HS_COLOR, float),
    (("x", "y"), ATTR_XY_COLOR, float),
    (("r", "g", "b", "c", "w"), ATTR_RGBWW_COLOR, int),
    (("r", "g", "b", "w"), ATTR_RGBW_COLOR, int),
    (("r", "g", "b"), ATTR_RGB_COLOR, int),
)


def _light_command(entity_id: str, payload: str) -> ServiceCall:
    try:
        msg = json.loads(payload)
    except (TypeError, ValueError) as err:
        raise ValueError(f"invalid JSON: {payload!r}") from err
    if not isinstance(msg, dict):
        raise ValueError(f"invalid JSON object: {payload!r}")
    data: dict[str, Any] = {ATTR_ENTITY_ID: entity_id}
    if ATTR_TRANSITION in msg:
        data[ATTR_TRANSITION] = msg[ATTR_TRANSITION]
    state = msg.get("state")
    if state == "OFF":
        return ServiceCall("light", "turn_off", data)
    if state != "ON":
        raise ValueError(f"invalid light state: {state!r}")
    if "brightness" in msg:
        data[ATTR_BRIGHTNESS] = int(msg["brightness"])
    if "color_temp" in msg:  # the mirror's discovery sets color_temp_kelvin, so this is already kelvin
        data[ATTR_COLOR_TEMP_KELVIN] = int(msg["color_temp"])
    if "white" in msg:  # white color mode: the value is the brightness in that mode
        data[ATTR_WHITE] = int(msg["white"])
    for key, attr in (("effect", ATTR_EFFECT), ("flash", ATTR_FLASH)):
        if key in msg:
            data[attr] = msg[key]
    color = msg.get("color")
    if isinstance(color, dict):
        for keys, attr, cast in _COLOR_COMMANDS:
            if all(k in color for k in keys):
                data[attr] = [cast(color[k]) for k in keys]
                break
    return ServiceCall("light", "turn_on", data)
