"""YAML configuration: schema and the parsed, normalised settings the mirror works with."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import voluptuous as vol

from homeassistant.components import mqtt
from homeassistant.const import CONF_ENTITIES, CONF_INCLUDE
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.entityfilter import INCLUDE_EXCLUDE_BASE_FILTER_SCHEMA, convert_include_exclude_filter
from homeassistant.helpers.typing import ConfigType

from .const import (
    AVAIL_PAYLOAD_AVAILABLE,
    AVAIL_PAYLOAD_NOT_AVAILABLE,
    AVAIL_TOPIC,
    DERIVED,
    DISCOVERY_PREFIX_SUFFIX,
    DOMAIN,
    OPT_BASE_TOPIC,
    OPT_DISCOVERY_PREFIX,
    OPT_ENTITY_ID_PREFIX,
    OPT_EXTRA_AVAILABILITY,
    OPT_PUBLISH_ATTRIBUTES,
    OPT_PUBLISH_TIMESTAMPS,
    OPT_UNIQUE_ID_PREFIX,
    OPTION_DEFAULTS,
    PAYLOAD_OFFLINE,
    PAYLOAD_ONLINE,
    REQUIRED,
)

_availability_item = vol.Schema(
    {
        vol.Required(AVAIL_TOPIC): mqtt.valid_subscribe_topic,
        vol.Optional(AVAIL_PAYLOAD_AVAILABLE, default=PAYLOAD_ONLINE): cv.string,
        vol.Optional(AVAIL_PAYLOAD_NOT_AVAILABLE, default=PAYLOAD_OFFLINE): cv.string,
    }
)

_VALIDATORS: dict[str, Callable[[Any], Any]] = {
    OPT_BASE_TOPIC: vol.All(mqtt.valid_publish_topic, lambda v: v.rstrip("/"), cv.string),
    OPT_DISCOVERY_PREFIX: vol.All(mqtt.valid_publish_topic, lambda v: v.rstrip("/"), cv.string),
    OPT_UNIQUE_ID_PREFIX: vol.All(cv.string, vol.Length(min=1)),
    OPT_ENTITY_ID_PREFIX: vol.All(cv.string, vol.Match(r"^[a-z0-9_]*$")),
    OPT_PUBLISH_ATTRIBUTES: cv.boolean,
    OPT_PUBLISH_TIMESTAMPS: cv.boolean,
    OPT_EXTRA_AVAILABILITY: vol.All(cv.ensure_list, [_availability_item]),
}


def _schema_key(option: str) -> vol.Marker:
    default = OPTION_DEFAULTS[option]
    if default is REQUIRED:
        return vol.Required(option)
    if default is DERIVED:
        return vol.Optional(option)
    return vol.Optional(option, default=default)


MIRROR_SCHEMA = INCLUDE_EXCLUDE_BASE_FILTER_SCHEMA.extend(
    {_schema_key(option): validator for option, validator in _VALIDATORS.items()}
)

CONFIG_SCHEMA = vol.Schema({DOMAIN: MIRROR_SCHEMA}, extra=vol.ALLOW_EXTRA)


@dataclass(frozen=True, slots=True)
class AvailabilityTopic:
    """An extra topic the mirrored entities depend on (e.g. the bridge connection state)."""

    topic: str
    payload_available: str = PAYLOAD_ONLINE
    payload_not_available: str = PAYLOAD_OFFLINE


@dataclass(frozen=True, slots=True)
class MirrorConfig:
    """Validated settings. Topic prefixes are stored without a trailing slash."""

    base_topic: str
    discovery_prefix: str
    unique_id_prefix: str
    entity_id_prefix: str = ""
    publish_attributes: bool = False
    publish_timestamps: bool = False
    extra_availability: tuple[AvailabilityTopic, ...] = ()
    explicit_entities: frozenset[str] = frozenset()  # listed one by one under include: entities
    entity_filter: Callable[[str], bool] = lambda _entity_id: True

    @classmethod
    def from_yaml(cls, conf: ConfigType) -> MirrorConfig:
        """Build from the dict CONFIG_SCHEMA produced, filling the defaults derived from base_topic."""
        base = conf[OPT_BASE_TOPIC]
        return cls(
            base_topic=base,
            discovery_prefix=conf.get(OPT_DISCOVERY_PREFIX) or f"{base}{DISCOVERY_PREFIX_SUFFIX}",
            unique_id_prefix=conf.get(OPT_UNIQUE_ID_PREFIX) or base.replace("/", "_"),
            entity_id_prefix=conf[OPT_ENTITY_ID_PREFIX],
            publish_attributes=conf[OPT_PUBLISH_ATTRIBUTES],
            publish_timestamps=conf[OPT_PUBLISH_TIMESTAMPS],
            extra_availability=tuple(AvailabilityTopic(**item) for item in conf[OPT_EXTRA_AVAILABILITY]),
            explicit_entities=frozenset((conf.get(CONF_INCLUDE) or {}).get(CONF_ENTITIES) or ()),
            entity_filter=convert_include_exclude_filter(conf),
        )
