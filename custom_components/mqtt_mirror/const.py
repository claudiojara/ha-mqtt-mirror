"""Constants shared by every module of MQTT Mirror."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "mqtt_mirror"

# --------------------------------------------------------------------------- configuration
#
# Every YAML option and its default. config.py turns this table into the voluptuous schema, so adding an
# option means adding one line here and its validator there.

OPT_BASE_TOPIC: Final = "base_topic"
OPT_DISCOVERY_PREFIX: Final = "discovery_prefix"
OPT_UNIQUE_ID_PREFIX: Final = "unique_id_prefix"
OPT_ENTITY_ID_PREFIX: Final = "entity_id_prefix"
OPT_PUBLISH_ATTRIBUTES: Final = "publish_attributes"
OPT_PUBLISH_TIMESTAMPS: Final = "publish_timestamps"
OPT_EXTRA_AVAILABILITY: Final = "extra_availability"

# Keys of each extra_availability item
AVAIL_TOPIC: Final = "topic"
AVAIL_PAYLOAD_AVAILABLE: Final = "payload_available"
AVAIL_PAYLOAD_NOT_AVAILABLE: Final = "payload_not_available"


class _Required:
    """Marker: the option has no default and must be configured."""

    def __repr__(self) -> str:
        return "REQUIRED"


class _Derived:
    """Marker: the default is computed from base_topic when the configuration is parsed."""

    def __repr__(self) -> str:
        return "DERIVED"


REQUIRED: Final = _Required()
DERIVED: Final = _Derived()

OPTION_DEFAULTS: Final[dict[str, object]] = {
    OPT_BASE_TOPIC: REQUIRED,
    OPT_DISCOVERY_PREFIX: DERIVED,  # "<base_topic>_discovery"
    OPT_UNIQUE_ID_PREFIX: DERIVED,  # base_topic with "/" replaced by "_"
    OPT_ENTITY_ID_PREFIX: "",
    OPT_PUBLISH_ATTRIBUTES: False,
    OPT_PUBLISH_TIMESTAMPS: False,
    OPT_EXTRA_AVAILABILITY: [],
}

DISCOVERY_PREFIX_SUFFIX: Final = "_discovery"

# --------------------------------------------------------------------------- services

SERVICE_UNPUBLISH_ALL: Final = "unpublish_all"
SERVICE_REPUBLISH_ALL: Final = "republish_all"

# --------------------------------------------------------------------------- MQTT payloads

PAYLOAD_ONLINE: Final = "online"
PAYLOAD_OFFLINE: Final = "offline"
PAYLOAD_PRESS: Final = "PRESS"
PAYLOAD_OPEN: Final = "OPEN"
PAYLOAD_CLOSE: Final = "CLOSE"
PAYLOAD_STOP: Final = "STOP"

# --------------------------------------------------------------------------- topic layout
#
# Every entity lives under <base_topic>/<domain>/<object_id>/ and uses these leaves.

LEAF_STATE: Final = "state"
LEAF_ATTRIBUTES: Final = "attributes"
LEAF_AVAILABILITY: Final = "availability"
LEAF_POSITION: Final = "position"
LEAF_LAST_UPDATED: Final = "last_updated"
LEAF_LAST_CHANGED: Final = "last_changed"
LEAF_SET: Final = "set"  # commands for every domain (JSON for lights)
LEAF_SET_POSITION: Final = "set_position"  # covers only

# Source domain -> MQTT discovery component created on the receiving side
DISCOVERY_COMPONENT: Final[dict[str, str]] = {
    "binary_sensor": "binary_sensor",
    "button": "button",
    "cover": "cover",
    "device_tracker": "device_tracker",
    "input_boolean": "switch",
    "input_button": "button",
    "light": "light",
    "scene": "scene",
    "script": "button",
    "sensor": "sensor",
    "switch": "switch",
}
