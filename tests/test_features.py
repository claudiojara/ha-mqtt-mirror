"""End-to-end checks for every feature the README promises that test_roundtrip.py does not cover.

Same approach as test_roundtrip.py: the source entities and the mirrors live in one Home Assistant, and the fake
bridge replays what the component publishes the way Mosquitto would deliver it.
"""

from __future__ import annotations

import json

import pytest

from homeassistant.components.mqtt.const import MQTT_CONNECTION_STATE
from homeassistant.const import EVENT_CALL_SERVICE, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from .test_roundtrip import Bridge, source_calls

DOMAIN = "mqtt_mirror"

OTHER_DOMAINS = {
    "base_topic": "remote",
    "discovery_prefix": "remote_disc",
    "entity_id_prefix": "remote_",
    "include": {
        "entities": [
            "switch.pump",
            "input_boolean.guest",
            "button.doorbell",
            "input_button.reset",
            "script.goodnight",
            "device_tracker.phone",
            "sensor.outdoor",
            "binary_sensor.leak",
        ]
    },
}


async def start(hass: HomeAssistant, mqtt_mock_entry, conf: dict, states: dict[str, tuple[str, dict]]):
    mqtt_mock = await mqtt_mock_entry()
    for entity_id, (state, attributes) in states.items():
        hass.states.async_set(entity_id, state, attributes)
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: conf})
    await hass.async_block_till_done()
    bridge = Bridge(hass, mqtt_mock)
    await bridge.deliver()
    await bridge.link(True)
    calls: list[dict] = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, lambda e: calls.append(dict(e.data)))
    return bridge, calls


@pytest.fixture
async def other_domains(hass: HomeAssistant, mqtt_mock_entry):
    states = {
        "switch.pump": ("on", {"friendly_name": "Pump"}),
        "input_boolean.guest": ("off", {"friendly_name": "Guest mode"}),
        "button.doorbell": ("unknown", {"friendly_name": "Doorbell"}),  # never pressed
        "input_button.reset": ("2026-11-27T10:00:00+00:00", {"friendly_name": "Reset"}),
        "script.goodnight": ("off", {"friendly_name": "Goodnight"}),
        "device_tracker.phone": ("home", {"friendly_name": "Phone", "source_type": "router"}),
        "sensor.outdoor": (
            "21.5",
            {
                "friendly_name": "Outdoor",
                "device_class": "temperature",
                "unit_of_measurement": "°C",
                "state_class": "measurement",
            },
        ),
        "binary_sensor.leak": ("off", {"friendly_name": "Leak", "device_class": "moisture"}),
    }
    bridge, calls = await start(hass, mqtt_mock_entry, OTHER_DOMAINS, states)
    return hass, bridge, calls


async def test_switch_input_boolean_device_tracker_sensor_states(other_domains):
    hass, bridge, _ = other_domains
    assert hass.states.get("switch.remote_pump").state == "on"
    assert hass.states.get("switch.remote_guest").state == "off"
    assert hass.states.get("device_tracker.remote_phone").state == "home"
    sensor = hass.states.get("sensor.remote_outdoor")
    assert sensor.state == "21.5"
    assert sensor.attributes["device_class"] == "temperature"
    assert sensor.attributes["unit_of_measurement"] == "°C"
    assert sensor.attributes["state_class"] == "measurement"
    assert hass.states.get("binary_sensor.remote_leak").attributes["device_class"] == "moisture"

    hass.states.async_set("sensor.outdoor", "22.0", dict(sensor.attributes))
    hass.states.async_set("device_tracker.phone", "not_home", {"friendly_name": "Phone"})
    await hass.async_block_till_done()
    await bridge.deliver()
    assert hass.states.get("sensor.remote_outdoor").state == "22.0"
    assert hass.states.get("device_tracker.remote_phone").state == "not_home"


async def test_buttons_scripts_and_switches_run_on_the_source(other_domains):
    hass, bridge, calls = other_domains
    # input_boolean, input_button and script are not set up in the test Home Assistant: stand-in services
    for domain, service in (("input_boolean", "turn_on"), ("input_button", "press"), ("script", "turn_on")):
        async_mock_service(hass, domain, service)
    # buttons and scripts never used are available too (1.0.1)
    for entity_id in ("button.remote_doorbell", "button.remote_reset", "button.remote_goodnight"):
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE, entity_id

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.remote_pump"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.remote_guest"}, blocking=True)
    for button in ("button.remote_doorbell", "button.remote_reset", "button.remote_goodnight"):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await bridge.deliver()

    assert source_calls(calls, "switch", "turn_off", "switch.pump")
    assert source_calls(calls, "input_boolean", "turn_on", "input_boolean.guest")
    assert source_calls(calls, "button", "press", "button.doorbell")
    assert source_calls(calls, "input_button", "press", "input_button.reset")
    assert source_calls(calls, "script", "turn_on", "script.goodnight")


async def test_republishes_everything_when_mqtt_reconnects(other_domains):
    hass, bridge, _ = other_domains
    before = len(bridge.published())
    async_dispatcher_send(hass, MQTT_CONNECTION_STATE, True)
    await hass.async_block_till_done()
    topics = {t for t, *_ in bridge.published(before)}
    assert "remote_disc/switch/remote/pump/config" in topics
    assert "remote/sensor/outdoor/state" in topics


async def test_devices_are_mirrored_with_prefixed_identifiers(hass: HomeAssistant, mqtt_mock_entry):
    entry = MockConfigEntry(domain="hue")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("hue", "lamp-123")},
        manufacturer="Signify",
        model="LCT015",
        name="Ceiling lamp",
    )
    er.async_get(hass).async_get_or_create(
        "light", "hue", "lamp-123-light", suggested_object_id="ceiling", device_id=device.id
    )
    conf = {"base_topic": "remote", "discovery_prefix": "remote_disc", "include": {"entities": ["light.ceiling"]}}
    attrs = {"supported_color_modes": ["brightness"], "color_mode": "brightness", "brightness": 50}
    await start(hass, mqtt_mock_entry, conf, {"light.ceiling": ("on", attrs)})

    mirrors = [d for d in dr.async_get(hass).devices if ("mqtt", "remote_lamp-123") in d.identifiers]
    assert len(mirrors) == 1 and mirrors[0].id != device.id
    mirror = mirrors[0]
    assert (mirror.manufacturer, mirror.model, mirror.name) == ("Signify", "LCT015", "Ceiling lamp")


async def test_publish_attributes_and_timestamps(hass: HomeAssistant, mqtt_mock_entry):
    conf = {
        "base_topic": "remote",
        "publish_attributes": True,
        "publish_timestamps": True,
        "include": {"entities": ["sensor.outdoor"]},
    }
    attrs = {"device_class": "temperature", "unit_of_measurement": "°C", "friendly_name": "Outdoor"}
    bridge, _ = await start(hass, mqtt_mock_entry, conf, {"sensor.outdoor": ("21.5", attrs)})
    published = {t: p for t, p, *_ in bridge.published()}
    assert json.loads(published["remote/sensor/outdoor/unit_of_measurement"]) == "°C"
    assert json.loads(published["remote/sensor/outdoor/device_class"]) == "temperature"
    assert "remote/sensor/outdoor/last_updated" in published
    assert "remote/sensor/outdoor/last_changed" in published


async def test_filters_and_sensors_without_device_class(hass: HomeAssistant, mqtt_mock_entry):
    conf = {
        "base_topic": "remote",
        "include": {
            "domains": ["switch"],
            "entity_globs": ["sensor.garden_*"],
            "entities": ["sensor.listed_plain"],
        },
        "exclude": {"entities": ["switch.secret"]},
    }
    states = {
        "switch.pump": ("on", {}),
        "switch.secret": ("on", {}),
        "light.not_included": ("on", {}),
        "sensor.garden_temperature": ("20", {"device_class": "temperature", "unit_of_measurement": "°C"}),
        "sensor.garden_debug": ("7", {}),  # matched by a glob, no device class: not mirrored
        "sensor.listed_plain": ("ok", {}),  # no device class but listed one by one: mirrored
    }
    bridge, _ = await start(hass, mqtt_mock_entry, conf, states)
    configs = {t.split("/")[3] for t, p, *_ in bridge.published() if t.endswith("/config") and p}
    assert configs == {"pump", "garden_temperature", "listed_plain"}


async def test_shared_broker_discovery_prefix(hass: HomeAssistant, mqtt_mock_entry):
    conf = {"base_topic": "remote", "discovery_prefix": "homeassistant", "include": {"entities": ["switch.pump"]}}
    bridge, _ = await start(hass, mqtt_mock_entry, conf, {"switch.pump": ("on", {})})
    config = json.loads(next(p for t, p, *_ in bridge.published() if t == "homeassistant/switch/remote/pump/config"))
    assert config["cmd_t"] == "remote/switch/pump/set"
