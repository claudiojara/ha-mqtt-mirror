"""End-to-end inside one Home Assistant.

Source entities are published by mqtt_mirror; a fake "bridge" re-fires the published messages with the same topic
remapping a Mosquitto bridge does (remote_disc/... -> homeassistant/...), so the official MQTT integration creates
the mirrored entities, as the receiving Home Assistant would. Commands on the mirrored entities are fired back, and we
check the service call that reaches the source entity.
"""

from __future__ import annotations

import json

import pytest

from datetime import timedelta

from homeassistant.const import EVENT_CALL_SERVICE, EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_mqtt_message, async_fire_time_changed

DOMAIN = "mqtt_mirror"

CONFIG = {
    DOMAIN: {
        "base_topic": "remote",
        "discovery_prefix": "remote_disc",
        "entity_id_prefix": "remote_",
        "extra_availability": [
            {"topic": "bridge/remote/connected", "payload_available": "1", "payload_not_available": "0"},
            {"topic": "bridge/remote/ha_status"},
        ],
        "include": {
            "entities": [
                "light.ceiling_1",
                "light.floor_lamp",
                "binary_sensor.front_door",
                "scene.evening",
                "cover.curtain",
            ]
        },
    }
}

HUE = {
    "supported_color_modes": ["color_temp", "xy"],
    "color_mode": "xy",
    "brightness": 180,
    "xy_color": (0.5, 0.4),
    "hs_color": (30.0, 70.0),
    "rgb_color": (255, 160, 80),
    "min_color_temp_kelvin": 2000,
    "max_color_temp_kelvin": 6535,
    "friendly_name": "Ceiling 1",
    "supported_features": 44,
    "effect_list": ["None", "candle", "fire"],
    "effect": "None",
}
WIZ = {
    "supported_color_modes": ["color_temp", "rgbw"],
    "color_mode": "rgbw",
    "brightness": 120,
    "rgbw_color": (255, 0, 40, 90),
    "min_color_temp_kelvin": 2200,
    "max_color_temp_kelvin": 6500,
    "friendly_name": "Floor lamp",
    "supported_features": 4,
}


class Bridge:
    """Replays what our component published, as a Mosquitto bridge would deliver it to the other HA.

    Like a broker, it keeps the last retained message per topic and hands it to entities created later.
    """

    def __init__(self, hass: HomeAssistant, mqtt_mock) -> None:
        self.hass, self.mqtt_mock, self.seen = hass, mqtt_mock, 0
        self.retained: dict[str, str] = {}
        self.link_up = True

    def published(self, since: int = 0) -> list[tuple[str, str, int, bool]]:
        return [tuple(c.args[:4]) for c in self.mqtt_mock.async_publish.call_args_list[since:]]

    def local_retained(self) -> dict[str, str]:
        """What the publishing side's own broker keeps: the last retained payload per topic, as published."""
        kept: dict[str, str] = {}
        for topic, payload, _qos, retain in self.published():
            if retain and payload == "":
                kept.pop(topic, None)
            elif retain:
                kept[topic] = payload
        return kept

    @staticmethod
    def remap(topic: str) -> str | None:
        if topic.startswith("remote_disc/"):
            return "homeassistant/" + topic[len("remote_disc/") :]
        if topic.startswith("remote/"):
            return topic
        return None

    def _fire_link(self, retain: bool = False) -> None:
        # A broker sets the retain flag only when it replays a retained message to a new subscription;
        # live messages arrive with retain=False (HA's client drops repeated retained messages).
        async_fire_mqtt_message(self.hass, "bridge/remote/connected", "1" if self.link_up else "0", retain=retain)
        async_fire_mqtt_message(self.hass, "bridge/remote/ha_status", "online", retain=retain)

    async def deliver(self) -> None:
        calls = self.published(self.seen)
        self.seen += len(calls)
        new_config = False
        others: list[tuple[str, str]] = []
        for topic, payload, _qos, retain in calls:
            local = self.remap(topic)
            if local is None:
                continue
            if retain:
                if payload == "":
                    self.retained.pop(local, None)
                else:
                    self.retained[local] = payload
            if local.startswith("homeassistant/"):
                async_fire_mqtt_message(self.hass, local, payload)  # live: retain flag off
                new_config = True
            else:
                others.append((local, payload))
        await self.hass.async_block_till_done()
        if new_config:  # let discovery debouncers run (entity creation/removal is not instantaneous)
            async_fire_time_changed(self.hass, dt_util.utcnow() + timedelta(seconds=5))
            await self.hass.async_block_till_done()
        if new_config:  # new subscriptions get the retained messages, as Mosquitto does
            for topic, payload in self.retained.items():
                if not topic.startswith("homeassistant/"):
                    async_fire_mqtt_message(self.hass, topic, payload, retain=True)
            self._fire_link(retain=True)
        for topic, payload in others:
            async_fire_mqtt_message(self.hass, topic, payload)
        await self.hass.async_block_till_done()

    async def link(self, up: bool = True) -> None:
        self.link_up = up
        self._fire_link()
        await self.hass.async_block_till_done()


@pytest.fixture
async def setup(hass: HomeAssistant, mqtt_mock_entry):
    mqtt_mock = await mqtt_mock_entry()
    hass.states.async_set("light.ceiling_1", "on", HUE)
    hass.states.async_set("light.floor_lamp", "on", WIZ)
    hass.states.async_set("light.not_shared", "on", WIZ)
    hass.states.async_set("binary_sensor.front_door", "off", {"device_class": "door", "friendly_name": "Front door"})
    hass.states.async_set("scene.evening", "2026-11-26T18:00:00+00:00", {"friendly_name": "Evening"})
    hass.states.async_set(
        "cover.curtain", "open", {"current_position": 100, "supported_features": 7, "friendly_name": "Office blinds"}
    )
    assert await async_setup_component(hass, DOMAIN, CONFIG)
    await hass.async_block_till_done()
    bridge = Bridge(hass, mqtt_mock)
    await bridge.deliver()
    await bridge.link(True)
    calls: list[dict] = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, lambda e: calls.append(dict(e.data)))
    return hass, bridge, calls


def source_calls(calls, domain, service, entity_id):
    return [
        c
        for c in calls
        if c["domain"] == domain
        and c["service"] == service
        and c["service_data"].get("entity_id") in (entity_id, [entity_id])
    ]


async def test_f1_publishes_everything_at_startup_without_state_changes(setup):
    hass, bridge, _ = setup
    topics = {t for t, *_ in bridge.published()}
    for expected in (
        "remote_disc/light/remote/ceiling_1/config",
        "remote_disc/light/remote/floor_lamp/config",
        "remote_disc/binary_sensor/remote/front_door/config",
        "remote_disc/scene/remote/evening/config",
        "remote_disc/cover/remote/curtain/config",
        "remote/light/ceiling_1/state",
        "remote/cover/curtain/position",
    ):
        assert expected in topics
    assert not any("not_shared" in t for t in topics)


async def test_f2_mirrored_entity_ids_have_prefix(setup):
    hass, *_ = setup
    for entity_id in (
        "light.remote_ceiling_1",
        "light.remote_floor_lamp",
        "binary_sensor.remote_front_door",
        "scene.remote_evening",
        "cover.remote_curtain",
    ):
        assert hass.states.get(entity_id) is not None, entity_id


async def test_f4_hue_xy_color_and_brightness_survive(setup):
    hass, *_ = setup
    st = hass.states.get("light.remote_ceiling_1")
    assert st.state == "on"
    assert st.attributes["brightness"] == 180
    assert st.attributes["color_mode"] == "xy"
    assert tuple(st.attributes["xy_color"]) == (0.5, 0.4)
    assert set(st.attributes["supported_color_modes"]) == {"color_temp", "xy"}
    assert st.attributes["min_color_temp_kelvin"] == 2000
    assert st.attributes["max_color_temp_kelvin"] == 6535
    assert "candle" in st.attributes["effect_list"]


async def test_f4_wiz_rgbw_white_channel_survives(setup):
    hass, *_ = setup
    st = hass.states.get("light.remote_floor_lamp")
    assert st.attributes["color_mode"] == "rgbw"
    assert tuple(st.attributes["rgbw_color"]) == (255, 0, 40, 90)


async def test_f4_color_temp_in_kelvin(setup):
    hass, bridge, _ = setup
    hass.states.async_set(
        "light.floor_lamp", "on", {**WIZ, "color_mode": "color_temp", "color_temp_kelvin": 2700, "rgbw_color": None}
    )
    await hass.async_block_till_done()
    await bridge.deliver()
    st = hass.states.get("light.remote_floor_lamp")
    assert st.attributes["color_mode"] == "color_temp"
    assert st.attributes["color_temp_kelvin"] == 2700


async def test_light_off_mirrors(setup):
    hass, bridge, _ = setup
    hass.states.async_set(
        "light.ceiling_1",
        "off",
        {
            k: v
            for k, v in HUE.items()
            if k
            in (
                "supported_color_modes",
                "friendly_name",
                "supported_features",
                "effect_list",
                "min_color_temp_kelvin",
                "max_color_temp_kelvin",
            )
        },
    )
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("light.remote_ceiling_1").state == "off"


async def test_commands_from_mirror_reach_the_source_light(setup):
    hass, bridge, calls = setup
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.remote_floor_lamp", "rgbw_color": [10, 20, 30, 40], "brightness": 200},
        blocking=True,
    )
    await bridge.deliver()
    got = source_calls(calls, "light", "turn_on", "light.floor_lamp")
    assert got, calls
    data = got[-1]["service_data"]
    assert data["rgbw_color"] == [10, 20, 30, 40]
    assert data["brightness"] == 200

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.remote_ceiling_1", "color_temp_kelvin": 3000}, blocking=True
    )
    await bridge.deliver()
    assert source_calls(calls, "light", "turn_on", "light.ceiling_1")[-1]["service_data"]["color_temp_kelvin"] == 3000

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.remote_ceiling_1", "xy_color": [0.3, 0.3]}, blocking=True
    )
    await bridge.deliver()
    assert source_calls(calls, "light", "turn_on", "light.ceiling_1")[-1]["service_data"]["xy_color"] == [0.3, 0.3]

    await hass.services.async_call("light", "turn_off", {"entity_id": "light.remote_ceiling_1"}, blocking=True)
    await bridge.deliver()
    assert source_calls(calls, "light", "turn_off", "light.ceiling_1")


async def test_f3_bridge_down_makes_mirrors_unavailable_and_back(setup):
    hass, bridge, _ = setup
    await bridge.link(False)
    assert hass.states.get("light.remote_ceiling_1").state == STATE_UNAVAILABLE
    assert hass.states.get("binary_sensor.remote_front_door").state == STATE_UNAVAILABLE
    await bridge.link(True)
    assert hass.states.get("light.remote_ceiling_1").state == "on"


async def test_source_unavailable_mirrors_unavailable(setup):
    hass, bridge, _ = setup
    hass.states.async_set("light.ceiling_1", "unavailable", {"friendly_name": "Ceiling 1"})
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("light.remote_ceiling_1").state == STATE_UNAVAILABLE


async def test_binary_sensor_door(setup):
    hass, bridge, _ = setup
    st = hass.states.get("binary_sensor.remote_front_door")
    assert st.state == "off" and st.attributes["device_class"] == "door"
    hass.states.async_set("binary_sensor.front_door", "on", {"device_class": "door", "friendly_name": "Front door"})
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("binary_sensor.remote_front_door").state == "on"


async def test_f10_scene_activates_on_source(setup):
    hass, bridge, calls = setup
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.remote_evening"}, blocking=True)
    await bridge.deliver()
    assert source_calls(calls, "scene", "turn_on", "scene.evening")


async def test_never_activated_scene_is_available_and_works(setup):
    hass, bridge, calls = setup
    hass.states.async_set("scene.evening", "unknown", {"friendly_name": "Evening"})
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("scene.remote_evening").state != STATE_UNAVAILABLE
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.remote_evening"}, blocking=True)
    await bridge.deliver()
    assert source_calls(calls, "scene", "turn_on", "scene.evening")


async def test_f6_cover_position_and_commands(setup):
    hass, bridge, calls = setup
    st = hass.states.get("cover.remote_curtain")
    assert st.state == "open" and st.attributes["current_position"] == 100
    assert st.attributes["supported_features"] & 8 == 0  # no STOP: the Aqara curtain does not support it
    await hass.services.async_call(
        "cover", "set_cover_position", {"entity_id": "cover.remote_curtain", "position": 40}, blocking=True
    )
    await bridge.deliver()
    assert source_calls(calls, "cover", "set_cover_position", "cover.curtain")[-1]["service_data"]["position"] == 40
    await hass.services.async_call("cover", "close_cover", {"entity_id": "cover.remote_curtain"}, blocking=True)
    await bridge.deliver()
    assert source_calls(calls, "cover", "close_cover", "cover.curtain")
    hass.states.async_set(
        "cover.curtain",
        "closing",
        {"current_position": 60, "supported_features": 7, "friendly_name": "Office blinds"},
    )
    await hass.async_block_till_done()
    await bridge.deliver()
    st = hass.states.get("cover.remote_curtain")
    assert st.state == "closing" and st.attributes["current_position"] == 60


async def test_commands_for_entities_not_shared_are_ignored(setup):
    hass, bridge, calls = setup
    async_fire_mqtt_message(hass, "remote/light/not_shared/set", json.dumps({"state": "ON"}))
    async_fire_mqtt_message(hass, "remote/light/ceiling_1/set", "not json")
    async_fire_mqtt_message(hass, "remote/switch/../set", "ON")
    await hass.async_block_till_done()
    assert not source_calls(calls, "light", "turn_on", "light.not_shared")
    assert not source_calls(calls, "light", "turn_on", "light.ceiling_1")


async def test_f9_unpublish_all_removes_mirrors_and_pauses(setup):
    hass, bridge, calls = setup
    before = len(bridge.published())
    resp = await hass.services.async_call(DOMAIN, "unpublish_all", {}, blocking=True, return_response=True)
    assert resp["cleared_topics"] > 10
    cleared = bridge.published(before)
    assert cleared and all(payload == "" and retain for _t, payload, _q, retain in cleared)
    await bridge.deliver()
    for entity_id in ("light.remote_ceiling_1", "scene.remote_evening", "cover.remote_curtain"):
        assert hass.states.get(entity_id) is None, entity_id
    # paused: state changes are not published again
    n = len(bridge.published())
    hass.states.async_set("light.ceiling_1", "off", {"friendly_name": "Ceiling 1", "supported_color_modes": ["xy"]})
    await hass.async_block_till_done()
    assert len(bridge.published()) == n
    # republish_all brings everything back
    await hass.services.async_call(DOMAIN, "republish_all", {}, blocking=True)
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("light.remote_ceiling_1").state == "off"


async def test_removed_entity_is_removed_on_the_other_side(setup):
    hass, bridge, _ = setup
    hass.states.async_remove("binary_sensor.front_door")
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("binary_sensor.remote_front_door") is None


def discovery_config(bridge, topic: str) -> dict:
    payloads = [p for t, p, *_ in bridge.published() if t == topic and p]
    assert payloads, topic
    return json.loads(payloads[-1])


async def test_command_topics_use_set_for_every_domain(setup):
    hass, bridge, _ = setup
    light = discovery_config(bridge, "remote_disc/light/remote/floor_lamp/config")
    assert light["cmd_t"] == "remote/light/floor_lamp/set"
    assert light["uniq_id"] == "remote_light.floor_lamp"  # unique_id_prefix defaults to base_topic
    assert discovery_config(bridge, "remote_disc/scene/remote/evening/config")["cmd_t"] == "remote/scene/evening/set"
    cover = discovery_config(bridge, "remote_disc/cover/remote/curtain/config")
    assert cover["cmd_t"] == "remote/cover/curtain/set"
    assert cover["set_pos_t"] == "remote/cover/curtain/set_position"


async def test_f3b_offline_published_on_shutdown(setup):
    hass, bridge, _ = setup
    before = len(bridge.published())
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    sent = bridge.published(before)
    offline = {t for t, payload, _q, retain in sent if payload == "offline" and retain}
    assert offline == {
        "remote/light/ceiling_1/availability",
        "remote/light/floor_lamp/availability",
        "remote/binary_sensor/front_door/availability",
        "remote/scene/evening/availability",
        "remote/cover/curtain/availability",
    }
    await bridge.deliver()
    for entity_id in ("light.remote_ceiling_1", "binary_sensor.remote_front_door", "cover.remote_curtain"):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id
    # nothing published after the offline messages, even if states change during shutdown
    n = len(bridge.published())
    hass.states.async_set("light.ceiling_1", "off", {"friendly_name": "Ceiling 1"})
    await hass.async_block_till_done()
    assert len(bridge.published()) == n


async def test_default_prefixes_derive_from_base_topic(hass: HomeAssistant, mqtt_mock_entry):
    mqtt_mock = await mqtt_mock_entry()
    hass.states.async_set("switch.pump", "on", {"friendly_name": "Pump"})
    assert await async_setup_component(
        hass, DOMAIN, {DOMAIN: {"base_topic": "home/casa", "include": {"entities": ["switch.pump"]}}}
    )
    await hass.async_block_till_done()
    published = {c.args[0]: c.args[1] for c in mqtt_mock.async_publish.call_args_list}
    config = json.loads(published["home/casa_discovery/switch/home_casa/pump/config"])
    assert config["uniq_id"] == "home_casa_switch.pump"
    assert config["cmd_t"] == "home/casa/switch/pump/set"
    assert config["avty_t"] == "home/casa/switch/pump/availability"
    assert published["home/casa/switch/pump/state"] == "on"


async def test_removed_publish_discovery_option_is_rejected(hass: HomeAssistant, mqtt_mock_entry):
    await mqtt_mock_entry()
    assert not await async_setup_component(hass, DOMAIN, {DOMAIN: {"base_topic": "casa", "publish_discovery": True}})
