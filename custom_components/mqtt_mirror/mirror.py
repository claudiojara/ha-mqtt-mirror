"""The mirror: publishes included entities over MQTT discovery and executes the commands that come back."""

from __future__ import annotations

import logging

from homeassistant.components import mqtt
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .config import MirrorConfig
from .const import (
    LEAF_AVAILABILITY,
    LEAF_LAST_CHANGED,
    LEAF_LAST_UPDATED,
    LEAF_SET,
    LEAF_SET_POSITION,
    PAYLOAD_OFFLINE,
)
from .translate import (
    EntityMeta,
    build_discovery,
    build_state_messages,
    command_to_service,
    discovery_topic,
    dumps,
    entity_topic,
)

_LOGGER = logging.getLogger(__name__)

QOS = 1


class Mirror:
    """Publisher and command handler for one configuration."""

    def __init__(self, hass: HomeAssistant, cfg: MirrorConfig) -> None:
        self.hass = hass
        self.cfg = cfg
        # True after unpublish_all (until republish_all) and while Home Assistant shuts down.
        self.paused = False
        self._discovery: dict[str, str] = {}  # entity_id -> discovery JSON last published
        self._retained: dict[str, set[str]] = {}  # entity_id -> retained topics published for it

    def included(self, entity_id: str) -> bool:
        return self.cfg.entity_filter(entity_id)

    # ------------------------------------------------------------------ publishing

    async def _send(self, entity_id: str, topic: str, payload: str) -> None:
        """Publish retained and remember the topic, so unpublish can clear it later."""
        await mqtt.async_publish(self.hass, topic, payload, QOS, True)
        self._retained.setdefault(entity_id, set()).add(topic)

    async def _clear(self, topic: str) -> None:
        await mqtt.async_publish(self.hass, topic, "", QOS, True)

    def _registry_meta(self, entity_id: str) -> EntityMeta:
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None:
            return EntityMeta()
        device = None
        if entry.device_id and (dev := dr.async_get(self.hass).async_get(entry.device_id)):
            device = {
                "manufacturer": dev.manufacturer,
                "model": dev.model,
                "name": dev.name_by_user or dev.name,
                "sw_version": dev.sw_version,
                "identifiers": sorted(str(ident[1]) for ident in dev.identifiers),
            }
        return EntityMeta(name=entry.name or entry.original_name, in_registry=True, device=device)

    async def publish(self, state: State) -> None:
        """Publish discovery (only when it changed), state and availability of one entity."""
        entity_id = state.entity_id
        if self.paused or not self.included(entity_id):
            return
        attributes = dict(state.attributes)
        config = build_discovery(entity_id, attributes, self.cfg, self._registry_meta(entity_id))
        config_topic = discovery_topic(self.cfg, entity_id)
        if config is None or config_topic is None:
            return

        if self.cfg.publish_timestamps:
            for leaf, when in ((LEAF_LAST_UPDATED, state.last_updated), (LEAF_LAST_CHANGED, state.last_changed)):
                if when:
                    await self._send(entity_id, entity_topic(self.cfg, entity_id, leaf), when.isoformat())
        if self.cfg.publish_attributes:
            for name, value in attributes.items():
                await self._send(entity_id, entity_topic(self.cfg, entity_id, name), dumps(value))

        encoded = dumps(config)
        if self._discovery.get(entity_id) != encoded:  # first time, or e.g. the effect list changed
            await self._send(entity_id, config_topic, encoded)
            self._discovery[entity_id] = encoded
        for leaf, payload in build_state_messages(entity_id, state.state, attributes):
            await self._send(entity_id, entity_topic(self.cfg, entity_id, leaf), payload)

    async def publish_all(self) -> None:
        """Publish every included entity now (startup, MQTT reconnect, republish_all)."""
        self._discovery.clear()
        states = [s for s in self.hass.states.async_all() if self.included(s.entity_id)]
        for state in states:
            await self.publish(state)
        _LOGGER.info("Published %d entities under %s/", len(states), self.cfg.base_topic)

    async def unpublish(self, entity_id: str) -> None:
        """Clear every retained topic of one entity, discovery first.

        Removing the discovery config first makes the other side drop the entity (and its subscriptions) before
        the state topics are emptied, so it never tries to parse an empty state payload.
        """
        topics = self._retained.pop(entity_id, set())
        config_topic = discovery_topic(self.cfg, entity_id)
        for topic in sorted(topics, key=lambda t: (t != config_topic, t)):
            await self._clear(topic)
        self._discovery.pop(entity_id, None)

    async def unpublish_all(self) -> int:
        """Clear every retained message published so far and pause until republish_all or a restart."""
        self.paused = True
        count = sum(len(topics) for topics in self._retained.values())
        # Every discovery config first, then the rest (see unpublish).
        for entity_id, topics in self._retained.items():
            config_topic = discovery_topic(self.cfg, entity_id)
            if config_topic in topics:
                await self._clear(config_topic)
                topics.discard(config_topic)
        for entity_id in list(self._retained):
            await self.unpublish(entity_id)
        _LOGGER.warning("Cleared %d retained topics; publishing paused until restart or republish_all", count)
        return count

    async def mark_all_offline(self) -> None:
        """Home Assistant is stopping: tell the other side every mirrored entity is unavailable.

        The messages are retained, so the mirrors stay unavailable until this instance publishes them again on its
        next start. Publishing stays paused so late state changes during shutdown cannot undo it.
        """
        self.paused = True
        count = 0
        for entity_id, topics in self._retained.items():
            topic = entity_topic(self.cfg, entity_id, LEAF_AVAILABILITY)
            if topic in topics:
                await mqtt.async_publish(self.hass, topic, PAYLOAD_OFFLINE, QOS, True)
                count += 1
        _LOGGER.info("Marked %d mirrored entities offline before shutdown", count)

    async def on_state_changed(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if new_state is not None:
            await self.publish(new_state)
        elif self.included(event.data["entity_id"]):  # entity removed here: remove it on the other side too
            await self.unpublish(event.data["entity_id"])

    # ------------------------------------------------------------------ commands

    async def subscribe_commands(self) -> None:
        base = self.cfg.base_topic
        await mqtt.async_subscribe(self.hass, f"{base}/+/+/{LEAF_SET}", self.on_command)
        await mqtt.async_subscribe(self.hass, f"{base}/cover/+/{LEAF_SET_POSITION}", self.on_command)

    async def on_command(self, msg: mqtt.ReceiveMessage) -> None:
        parts = msg.topic.removeprefix(f"{self.cfg.base_topic}/").split("/")
        if len(parts) != 3:
            return
        domain, object_id, leaf = parts
        entity_id = f"{domain}.{object_id}"
        # Only entities this instance mirrors can be commanded, never anything else on this Home Assistant.
        if self.paused or not self.included(entity_id) or self.hass.states.get(entity_id) is None:
            _LOGGER.debug("Ignoring command for %s: not mirrored", entity_id)
            return
        payload = msg.payload.decode() if isinstance(msg.payload, bytes) else str(msg.payload)
        try:
            call = command_to_service(entity_id, leaf, payload)
        except (ValueError, KeyError, TypeError) as err:
            _LOGGER.error("Ignoring command on %s: %s", msg.topic, err)
            return
        _LOGGER.debug("Command %s -> %s.%s %s", msg.topic, call.domain, call.service, call.data)
        await self.hass.services.async_call(call.domain, call.service, call.data, blocking=False)
