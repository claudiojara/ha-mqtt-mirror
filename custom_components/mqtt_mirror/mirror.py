"""The mirror: publishes included entities over MQTT discovery and executes the commands that come back."""

from __future__ import annotations

import asyncio
import json
import logging

from homeassistant.components import mqtt
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

from .config import MirrorConfig
from .const import (
    DISCOVERY_TOPICS_LAYOUT,
    LEAF_AVAILABILITY,
    LEAF_LAST_CHANGED,
    LEAF_LAST_UPDATED,
    LEAF_SET,
    LEAF_SET_POSITION,
    MIGRATION_STORE_KEY,
    MIGRATION_STORE_VERSION,
    PAYLOAD_MIGRATE_DISCOVERY,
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
    legacy_discovery_topic,
)

_LOGGER = logging.getLogger(__name__)

QOS = 1
# Seconds to wait for the broker to replay the retained 1.0.x discovery configs after subscribing to them.
RETAINED_WAIT = 3.0
# Seconds between telling the other side to drop the 1.0.x discovery and publishing the new one, so it has unloaded
# the old entity (and freed its unique_id) before the new config arrives.
MIGRATION_PAUSE = 3.0


class Mirror:
    """Publisher and command handler for one configuration."""

    def __init__(self, hass: HomeAssistant, cfg: MirrorConfig) -> None:
        self.hass = hass
        self.cfg = cfg
        # True after unpublish_all (until republish_all) and while Home Assistant shuts down.
        self.paused = False
        self._discovery: dict[str, str] = {}  # entity_id -> discovery JSON last published
        self._retained: dict[str, set[str]] = {}  # entity_id -> retained topics published for it
        self._store: Store[dict[str, int]] = Store(hass, MIGRATION_STORE_VERSION, MIGRATION_STORE_KEY)
        self._migration_pending = False  # the 1.0.x discovery topics have not been moved yet
        self._migrating = False  # discovery is held back while the other side unloads the old entities
        self._publish_all_lock = asyncio.Lock()

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self._migration_pending = data.get("discovery_topics", 1) < DISCOVERY_TOPICS_LAYOUT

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
        if self.paused or self._migrating or not self.included(entity_id):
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
        async with self._publish_all_lock:
            migrated: list[str] = []
            if self._migration_pending:
                if not mqtt.is_connected(self.hass):
                    _LOGGER.debug("MQTT is not connected: publishing (and migrating) when it connects")
                    return
                migrated = await self._start_discovery_migration()
            self._discovery.clear()
            states = [s for s in self.hass.states.async_all() if self.included(s.entity_id)]
            for state in states:
                await self.publish(state)
            _LOGGER.info("Published %d entities under %s/", len(states), self.cfg.base_topic)
            if self._migration_pending:
                await self._finish_discovery_migration(migrated)

    # ------------------------------------------------------------------ migration from 1.0.x discovery topics

    async def _pause(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def _retained_configs(self, topics: set[str]) -> dict[str, str]:
        """The retained payloads the broker holds on these topics."""
        found: dict[str, str] = {}

        @callback
        def on_message(msg: mqtt.ReceiveMessage) -> None:
            if msg.retain and msg.payload and msg.topic in topics:
                found[msg.topic] = str(msg.payload)

        unsubscribes = [await mqtt.async_subscribe(self.hass, topic, on_message, QOS) for topic in sorted(topics)]
        try:
            await self._pause(RETAINED_WAIT)
        finally:
            for unsubscribe in unsubscribes:
                unsubscribe()
        return found

    async def _start_discovery_migration(self) -> list[str]:
        """First half of the one-time move from the 1.0.x discovery topics; returns the old topics to clear later.

        Only topics that still hold a retained 1.0.x config are touched, so a fresh install publishes nothing here.
        Home Assistant can migrate an MQTT entity to a new discovery topic only when it has a unique_id and a device:
        those get {"migrate_discovery": true} (the entity is unloaded but keeps its registry entry and device) and
        their old topic is cleared once the new config is out. Entities without a device are removed by clearing
        their old topic now; the new config re-creates them from the deleted registry entry, which brings back the
        same registry id, entity_id and user settings.
        """
        self._migrating = True
        try:
            candidates = {s.entity_id for s in self.hass.states.async_all()} | self.cfg.explicit_entities
            legacy = {
                topic: entity_id
                for entity_id in candidates
                if self.included(entity_id) and (topic := legacy_discovery_topic(self.cfg, entity_id))
            }
            found = await self._retained_configs(set(legacy))
            migrated: list[str] = []
            for topic, payload in sorted(found.items()):
                if self._has_device(payload, legacy[topic]):
                    await mqtt.async_publish(self.hass, topic, PAYLOAD_MIGRATE_DISCOVERY, QOS, True)
                    migrated.append(topic)
                else:
                    await self._clear(topic)
            if found:
                _LOGGER.info(
                    "Moving %d discovery configs from the 1.0 topics (%d migrated, %d re-created from the registry)",
                    len(found),
                    len(migrated),
                    len(found) - len(migrated),
                )
                await self._pause(MIGRATION_PAUSE)
            return migrated
        finally:
            self._migrating = False

    def _has_device(self, legacy_payload: str, entity_id: str) -> bool:
        """Whether the entity the other side created from this 1.0.x config has a device."""
        try:
            config = json.loads(legacy_payload)
        except ValueError:
            config = None
        if isinstance(config, dict) and "migrate_discovery" not in config:
            return "dev" in config
        # A previous attempt was interrupted after sending migrate_discovery: go by this side's registry.
        return self._registry_meta(entity_id).device is not None

    async def _finish_discovery_migration(self, migrated: list[str]) -> None:
        """Second half: the new configs are out, clear the old topics that were migrated and remember it."""
        for topic in migrated:
            await self._clear(topic)
        await self._store.async_save({"discovery_topics": DISCOVERY_TOPICS_LAYOUT})
        self._migration_pending = False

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
