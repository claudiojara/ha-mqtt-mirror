"""1.1 discovery topics (with the home's node id) and the one-time migration from the 1.0.x topics.

Same approach as test_roundtrip.py: the source entities and the mirrors live in one Home Assistant and the fake
bridge replays what is published the way Mosquitto would deliver it. During the migration waits, time passes: the
publishing side's broker replays its retained messages to new subscriptions and the bridge delivers what was published.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from homeassistant.components import mqtt
from homeassistant.components.mqtt.const import ATTR_DISCOVERY_TOPIC, MQTT_CONNECTION_STATE
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_mqtt_message,
    async_mock_service,
)

from custom_components.mqtt_mirror.config import CONFIG_SCHEMA, MirrorConfig
from custom_components.mqtt_mirror.mirror import Mirror
from custom_components.mqtt_mirror.translate import (
    build_discovery,
    build_state_messages,
    dumps,
    entity_topic,
    legacy_discovery_topic,
)

from .test_roundtrip import Bridge, source_calls

DOMAIN = "mqtt_mirror"
STORE_KEY = "mqtt_mirror.migration"
MIGRATE = '{"migrate_discovery": true}'

CONF = {
    "base_topic": "remote",
    "discovery_prefix": "remote_disc",
    "entity_id_prefix": "remote_",
    "include": {"entities": ["light.ceiling", "scene.evening", "input_boolean.guest", "script.goodnight"]},
}
# source entity -> (its 1.0.x discovery topic, its 1.1 discovery topic, the mirror on the other side)
ENTITIES = {
    "light.ceiling": (
        "remote_disc/light/ceiling/config",
        "remote_disc/light/remote/ceiling/config",
        "light.remote_ceiling",
    ),
    "scene.evening": (
        "remote_disc/scene/evening/config",
        "remote_disc/scene/remote/evening/config",
        "scene.remote_evening",
    ),
    "input_boolean.guest": (
        "remote_disc/switch/input_boolean/guest/config",
        "remote_disc/switch/remote/input_boolean_guest/config",
        "switch.remote_guest",
    ),
    "script.goodnight": (
        "remote_disc/button/script/goodnight/config",
        "remote_disc/button/remote/script_goodnight/config",
        "button.remote_goodnight",
    ),
}
OLD_TOPICS = {old for old, _new, _mirror in ENTITIES.values()}


async def add_sources(hass: HomeAssistant) -> None:
    """A Hue light that belongs to a device, and three entities without a device."""
    entry = MockConfigEntry(domain="hue")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("hue", "lamp-123")}, manufacturer="Signify", name="Ceiling"
    )
    er.async_get(hass).async_get_or_create(
        "light", "hue", "lamp-123-light", suggested_object_id="ceiling", device_id=device.id
    )
    hass.states.async_set(
        "light.ceiling", "on", {"supported_color_modes": ["brightness"], "color_mode": "brightness", "brightness": 50}
    )
    hass.states.async_set("scene.evening", "2026-11-26T18:00:00+00:00", {"friendly_name": "Evening"})
    hass.states.async_set("input_boolean.guest", "on", {"friendly_name": "Guest mode"})
    hass.states.async_set("script.goodnight", "off", {"friendly_name": "Goodnight"})


async def publish_like_1_0(hass: HomeAssistant, conf: dict) -> None:
    """What 1.0.x published: the same discovery config and state, on the old discovery topics."""
    cfg = MirrorConfig.from_yaml(CONFIG_SCHEMA({DOMAIN: conf})[DOMAIN])
    old = Mirror(hass, cfg)
    for state in hass.states.async_all():
        entity_id = state.entity_id
        if not cfg.entity_filter(entity_id):
            continue
        config = build_discovery(entity_id, dict(state.attributes), cfg, old._registry_meta(entity_id))
        await mqtt.async_publish(hass, legacy_discovery_topic(cfg, entity_id), dumps(config), 1, True)
        for leaf, payload in build_state_messages(entity_id, state.state, dict(state.attributes)):
            await mqtt.async_publish(hass, entity_topic(cfg, entity_id, leaf), payload, 1, True)


def time_passes(hass: HomeAssistant, bridge: Bridge):
    """Stand-in for Mirror._pause: what happens on the network while the mirror waits."""

    async def pause(_mirror: Mirror, _seconds: float) -> None:
        for topic, payload in bridge.local_retained().items():  # replayed to new subscriptions
            if topic.startswith("remote_disc/"):
                async_fire_mqtt_message(hass, topic, payload, retain=True)
        await bridge.deliver()

    return pause


async def set_up_1_1(hass: HomeAssistant, bridge: Bridge, conf: dict = CONF) -> None:
    with patch.object(Mirror, "_pause", time_passes(hass, bridge)):
        assert await async_setup_component(hass, DOMAIN, {DOMAIN: conf})
        await hass.async_block_till_done()
        await bridge.deliver()


def discovered_on(hass: HomeAssistant, entity_id: str) -> str:
    """The discovery topic the other side created this entity from."""
    for platform in async_get_platforms(hass, "mqtt"):
        if entity_id in platform.entities:
            return platform.entities[entity_id]._discovery_data[ATTR_DISCOVERY_TOPIC]
    raise AssertionError(f"{entity_id} is not loaded")


def mqtt_entities(hass: HomeAssistant) -> list[er.RegistryEntry]:
    return [e for e in er.async_get(hass).entities.values() if e.platform == "mqtt"]


def to_other_side(topic: str) -> str:
    return "homeassistant/" + topic.removeprefix("remote_disc/")


# --------------------------------------------------------------------------- 1.1 topics


async def test_discovery_topics_include_the_node_id(hass: HomeAssistant, mqtt_mock_entry):
    mqtt_mock = await mqtt_mock_entry()
    await add_sources(hass)
    # same object_id as the script: both become buttons, and their discovery topics must not collide
    hass.states.async_set("input_button.goodnight", "unknown", {"friendly_name": "Goodnight button"})
    conf = {**CONF, "include": {"entities": [*CONF["include"]["entities"], "input_button.goodnight"]}}
    bridge = Bridge(hass, mqtt_mock)
    await set_up_1_1(hass, bridge, conf)
    await bridge.link(True)

    configs = {t: json.loads(p) for t, p, *_ in bridge.published() if t.endswith("/config") and p}
    assert set(configs) == {new for _old, new, _mirror in ENTITIES.values()} | {
        "remote_disc/button/remote/input_button_goodnight/config"
    }
    # state and command topics, unique_id and default entity_id are those of 1.0
    light = configs["remote_disc/light/remote/ceiling/config"]
    assert (light["uniq_id"], light["def_ent_id"]) == ("remote_light.ceiling", "light.remote_ceiling")
    assert (light["stat_t"], light["cmd_t"]) == ("remote/light/ceiling/state", "remote/light/ceiling/set")
    switch = configs["remote_disc/switch/remote/input_boolean_guest/config"]
    assert (switch["uniq_id"], switch["def_ent_id"]) == ("remote_input_boolean.guest", "switch.remote_guest")
    assert switch["cmd_t"] == "remote/input_boolean/guest/set"
    script = configs["remote_disc/button/remote/script_goodnight/config"]
    button = configs["remote_disc/button/remote/input_button_goodnight/config"]
    assert (script["uniq_id"], script["cmd_t"]) == ("remote_script.goodnight", "remote/script/goodnight/set")
    assert (button["uniq_id"], button["cmd_t"]) == (
        "remote_input_button.goodnight",
        "remote/input_button/goodnight/set",
    )

    # the other side discovered every one of them from its new topic
    reg = er.async_get(hass)
    for source, (_old, new, mirror) in ENTITIES.items():
        assert reg.async_get_entity_id(mirror.split(".")[0], "mqtt", f"remote_{source}") == mirror
        assert discovered_on(hass, mirror) == to_other_side(new)
        assert hass.states.get(mirror).state != "unavailable", mirror
    assert reg.async_get_entity_id("button", "mqtt", "remote_input_button.goodnight") is not None
    assert not any(t in OLD_TOPICS for t, *_ in bridge.published())


async def test_fresh_install_sends_no_migration_messages(hass: HomeAssistant, mqtt_mock_entry, hass_storage):
    mqtt_mock = await mqtt_mock_entry()
    await add_sources(hass)
    bridge = Bridge(hass, mqtt_mock)
    await set_up_1_1(hass, bridge)

    published = bridge.published()
    assert not any(t in OLD_TOPICS for t, *_ in published)
    assert not any(p == MIGRATE for _t, p, *_ in published)
    assert not any(t in OLD_TOPICS for t in bridge.local_retained())
    assert hass_storage[STORE_KEY]["data"] == {"discovery_topics": 2}
    assert len(mqtt_entities(hass)) == len(ENTITIES)


# --------------------------------------------------------------------------- migration from 1.0.x


@pytest.fixture
async def upgraded(hass: HomeAssistant, mqtt_mock_entry, hass_storage):
    """A 1.0.x install whose mirrors exist on the other side, then upgraded to 1.1."""
    mqtt_mock = await mqtt_mock_entry()
    await add_sources(hass)
    bridge = Bridge(hass, mqtt_mock)
    await publish_like_1_0(hass, CONF)
    await bridge.deliver()
    await bridge.link(True)

    reg = er.async_get(hass)
    for old, _new, mirror in ENTITIES.values():
        assert discovered_on(hass, mirror) == to_other_side(old)
    # what users did with the mirrors on the other side must survive the upgrade
    reg.async_update_entity("scene.remote_evening", name="Movie night", icon="mdi:movie")
    reg.async_update_entity("switch.remote_guest", hidden_by=er.RegistryEntryHider.USER)
    before = {mirror: reg.async_get(mirror) for _old, _new, mirror in ENTITIES.values()}
    assert len(mqtt_entities(hass)) == len(ENTITIES)
    since = len(bridge.published())

    await set_up_1_1(hass, bridge)
    await bridge.link(True)
    return hass, bridge, before, since


async def test_upgrade_keeps_the_entities(upgraded):
    hass, bridge, before, _since = upgraded
    reg = er.async_get(hass)
    for _old, new, mirror in ENTITIES.values():
        entry = reg.async_get(mirror)
        assert entry is not None, mirror
        assert (entry.id, entry.entity_id, entry.unique_id) == (
            before[mirror].id,
            before[mirror].entity_id,
            before[mirror].unique_id,
        )
        assert entry.device_id == before[mirror].device_id
        assert discovered_on(hass, mirror) == to_other_side(new)
        assert hass.states.get(mirror).state != "unavailable", mirror
    # no duplicates (e.g. light.remote_ceiling_2): one mqtt entity per source entity
    assert sorted(e.entity_id for e in mqtt_entities(hass)) == sorted(m for *_t, m in ENTITIES.values())
    assert before["light.remote_ceiling"].device_id is not None  # migrated through Home Assistant's migration
    scene = reg.async_get("scene.remote_evening")
    assert (scene.name, scene.icon) == ("Movie night", "mdi:movie")
    assert reg.async_get("switch.remote_guest").hidden_by == er.RegistryEntryHider.USER
    assert hass.states.get("light.remote_ceiling").attributes["brightness"] == 50
    assert hass.states.get("switch.remote_guest").state == "on"


async def test_upgrade_messages_and_old_topics_cleared(upgraded):
    hass, bridge, _before, since = upgraded
    sent = bridge.published(since)
    order = [(t, p, retain) for t, p, _q, retain in sent]

    def index(topic: str, payload=None) -> int:
        return next(i for i, (t, p, _r) in enumerate(order) if t == topic and (payload is None or p == payload))

    light_old, light_new, _ = ENTITIES["light.ceiling"]
    # the light has a device: Home Assistant's migration, then the new config, then the old topic is cleared
    assert (light_old, MIGRATE, True) in order
    assert index(light_old, MIGRATE) < index(light_new) < index(light_old, "")
    # no device: Home Assistant cannot migrate it, the old topic is cleared before the new config
    for source in ("scene.evening", "input_boolean.guest", "script.goodnight"):
        old, new, _ = ENTITIES[source]
        assert not any(t == old and p == MIGRATE for t, p, _r in order), source
        assert index(old, "") < index(new), source
    for old in OLD_TOPICS:
        assert (old, "", True) in order, old
        assert old not in bridge.local_retained(), old
    assert hass.states.get("light.remote_ceiling") is not None
    assert bridge.local_retained()[light_new]


async def test_upgrade_migrates_only_once(upgraded, hass_storage):
    hass, bridge, before, _since = upgraded
    assert hass_storage[STORE_KEY]["data"] == {"discovery_topics": 2}
    n = len(bridge.published())
    async_dispatcher_send(hass, MQTT_CONNECTION_STATE, True)  # republishes everything
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "republish_all", {}, blocking=True)
    await hass.async_block_till_done()
    await bridge.deliver()
    again = bridge.published(n)
    assert again
    assert not any(t in OLD_TOPICS or p == MIGRATE for t, p, *_ in again)
    reg = er.async_get(hass)
    assert all(reg.async_get(m).id == before[m].id for m in before)
    assert len(mqtt_entities(hass)) == len(ENTITIES)


async def test_unpublish_all_after_upgrade_clears_the_new_topics(upgraded):
    hass, bridge, _before, _since = upgraded
    n = len(bridge.published())
    await hass.services.async_call(DOMAIN, "unpublish_all", {}, blocking=True)
    cleared = {t for t, p, _q, retain in bridge.published(n) if p == "" and retain}
    assert {new for _old, new, _m in ENTITIES.values()} <= cleared
    await bridge.deliver()
    assert all(hass.states.get(m) is None for *_t, m in ENTITIES.values())


async def test_commands_work_after_upgrade(upgraded):
    hass, bridge, _before, _since = upgraded
    calls: list[dict] = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, lambda e: calls.append(dict(e.data)))
    async_mock_service(hass, "script", "turn_on")
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.remote_evening"}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": "button.remote_goodnight"}, blocking=True)
    await hass.services.async_call("light", "turn_off", {"entity_id": "light.remote_ceiling"}, blocking=True)
    await bridge.deliver()
    assert source_calls(calls, "scene", "turn_on", "scene.evening")
    assert source_calls(calls, "script", "turn_on", "script.goodnight")
    assert source_calls(calls, "light", "turn_off", "light.ceiling")


async def test_no_migration_when_already_done(hass: HomeAssistant, mqtt_mock_entry, hass_storage):
    """Next start after the migration (the store says so): the old topics are never looked at again."""
    hass_storage[STORE_KEY] = {"version": 1, "key": STORE_KEY, "data": {"discovery_topics": 2}}
    mqtt_mock = await mqtt_mock_entry()
    await add_sources(hass)
    bridge = Bridge(hass, mqtt_mock)
    await publish_like_1_0(hass, CONF)  # leftovers that must not trigger anything
    since = len(bridge.published())
    await set_up_1_1(hass, bridge)
    sent = bridge.published(since)
    assert sent
    assert not any(t in OLD_TOPICS or p == MIGRATE for t, p, *_ in sent)


async def test_migration_waits_for_mqtt(hass: HomeAssistant, mqtt_mock_entry, hass_storage):
    """Without a broker connection the old topics cannot be read: nothing is published or remembered yet."""
    mqtt_mock = await mqtt_mock_entry()
    await add_sources(hass)
    bridge = Bridge(hass, mqtt_mock)
    await publish_like_1_0(hass, CONF)
    await bridge.deliver()
    since = len(bridge.published())
    with patch("custom_components.mqtt_mirror.mirror.mqtt.is_connected", return_value=False):
        await set_up_1_1(hass, bridge)
    assert bridge.published(since) == []
    assert STORE_KEY not in hass_storage

    with patch.object(Mirror, "_pause", time_passes(hass, bridge)):
        async_dispatcher_send(hass, MQTT_CONNECTION_STATE, True)
        await hass.async_block_till_done()
    await bridge.deliver()
    assert any(t == ENTITIES["light.ceiling"][0] and p == MIGRATE for t, p, *_ in bridge.published(since))
    assert hass_storage[STORE_KEY]["data"] == {"discovery_topics": 2}
    for _old, new, mirror in ENTITIES.values():
        assert discovered_on(hass, mirror) == to_other_side(new)
