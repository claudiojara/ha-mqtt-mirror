"""Unit tests for the pure translation helpers."""

import pytest

from custom_components.mqtt_mirror.config import CONFIG_SCHEMA, MirrorConfig
from custom_components.mqtt_mirror.translate import (
    build_state_messages,
    command_to_service,
    discovery_topic,
    legacy_discovery_topic,
    light_state_payload,
)


def mirror_config(**conf) -> MirrorConfig:
    return MirrorConfig.from_yaml(CONFIG_SCHEMA({"mqtt_mirror": conf})["mqtt_mirror"])


@pytest.mark.parametrize(
    ("conf", "entity_id", "topic", "legacy"),
    [
        (
            {"base_topic": "jarahome"},
            "light.comedor",
            "jarahome_discovery/light/jarahome/comedor/config",
            "jarahome_discovery/light/comedor/config",
        ),
        (
            {"base_topic": "jarahome", "discovery_prefix": "jarahome_disc"},
            "light.comedor",
            "jarahome_disc/light/jarahome/comedor/config",
            "jarahome_disc/light/comedor/config",
        ),
        (
            {"base_topic": "jarahome", "discovery_prefix": "jarahome_disc"},
            "script.goodnight",
            "jarahome_disc/button/jarahome/script_goodnight/config",
            "jarahome_disc/button/script/goodnight/config",
        ),
        (
            {"base_topic": "jarahome", "discovery_prefix": "jarahome_disc"},
            "input_button.goodnight",
            "jarahome_disc/button/jarahome/input_button_goodnight/config",
            "jarahome_disc/button/input_button/goodnight/config",
        ),
        (
            {"base_topic": "jarahome", "discovery_prefix": "jarahome_disc"},
            "input_boolean.guest",
            "jarahome_disc/switch/jarahome/input_boolean_guest/config",
            "jarahome_disc/switch/input_boolean/guest/config",
        ),
        (  # node id: unique_id_prefix (base_topic with "/" -> "_" by default), other characters -> "_"
            {"base_topic": "home/casa"},
            "switch.pump",
            "home/casa_discovery/switch/home_casa/pump/config",
            "home/casa_discovery/switch/pump/config",
        ),
        (
            {"base_topic": "casa", "unique_id_prefix": "casa de Ana.v2-b"},
            "sensor.outdoor",
            "casa_discovery/sensor/casa_de_Ana_v2-b/outdoor/config",
            "casa_discovery/sensor/outdoor/config",
        ),
    ],
)
def test_discovery_topics(conf, entity_id, topic, legacy):
    cfg = mirror_config(**conf)
    assert discovery_topic(cfg, entity_id) == topic
    assert legacy_discovery_topic(cfg, entity_id) == legacy


def test_no_discovery_topic_for_domains_not_mirrored():
    cfg = mirror_config(base_topic="casa")
    assert discovery_topic(cfg, "climate.living") is None
    assert legacy_discovery_topic(cfg, "climate.living") is None


@pytest.mark.parametrize(
    ("entity_id", "leaf", "payload", "expected"),
    [
        ("switch.pump", "set", "on", ("switch", "turn_on", {})),
        ("input_boolean.guest", "set", "off", ("input_boolean", "turn_off", {})),
        ("button.doorbell", "set", "PRESS", ("button", "press", {})),
        ("input_button.reset", "set", "PRESS", ("input_button", "press", {})),
        ("script.goodnight", "set", "PRESS", ("script", "turn_on", {})),
        ("cover.garage", "set", "STOP", ("cover", "stop_cover", {})),
        ("cover.garage", "set_position", "35", ("cover", "set_cover_position", {"position": 35})),
        (
            "light.desk",
            "set",
            '{"state": "ON", "color": {"r": 1, "g": 2, "b": 3, "c": 4, "w": 5}}',
            ("light", "turn_on", {"rgbww_color": [1, 2, 3, 4, 5]}),
        ),
        ("light.desk", "set", '{"state": "OFF", "transition": 2}', ("light", "turn_off", {"transition": 2})),
        ("light.desk", "set", '{"state": "ON", "white": 180}', ("light", "turn_on", {"white": 180})),
        (
            "light.desk",
            "set",
            '{"state": "ON", "effect": "candle", "flash": "short"}',
            ("light", "turn_on", {"effect": "candle", "flash": "short"}),
        ),
        (
            "light.desk",
            "set",
            '{"state": "ON", "color": {"h": 240, "s": 100}}',
            ("light", "turn_on", {"hs_color": [240.0, 100.0]}),
        ),
        (
            "light.desk",
            "set",
            '{"state": "ON", "color": {"x": 0.3, "y": 0.4}}',
            ("light", "turn_on", {"xy_color": [0.3, 0.4]}),
        ),
        (
            "light.desk",
            "set",
            '{"state": "ON", "color": {"r": 255, "g": 0, "b": 0}}',
            ("light", "turn_on", {"rgb_color": [255, 0, 0]}),
        ),
        (
            "light.desk",
            "set",
            '{"state": "ON", "brightness": 50, "color_temp": 2700, "transition": 1}',
            ("light", "turn_on", {"brightness": 50, "color_temp_kelvin": 2700, "transition": 1}),
        ),
    ],
)
def test_command_to_service(entity_id, leaf, payload, expected):
    call = command_to_service(entity_id, leaf, payload)
    domain, service, extra = expected
    assert (call.domain, call.service, call.data) == (domain, service, {"entity_id": entity_id, **extra})


@pytest.mark.parametrize(
    ("entity_id", "leaf", "payload"),
    [
        ("switch.pump", "set", "toggle"),
        ("light.desk", "set", "ON"),  # lights take JSON only
        ("light.desk", "set_position", "10"),
        ("cover.garage", "set_position", "150"),
        ("sensor.temp", "set", "on"),
    ],
)
def test_invalid_commands_raise(entity_id, leaf, payload):
    with pytest.raises(ValueError):
        command_to_service(entity_id, leaf, payload)


def test_light_state_rgbww_and_kelvin():
    rgbww = light_state_payload("on", {"color_mode": "rgbww", "brightness": 50, "rgbww_color": (1, 2, 3, 4, 5)})
    assert rgbww == {
        "state": "ON",
        "brightness": 50,
        "color": {"r": 1, "g": 2, "b": 3, "c": 4, "w": 5},
        "color_mode": "rgbww",
    }
    ct = light_state_payload("on", {"color_mode": "color_temp", "color_temp_kelvin": 2700})
    assert ct == {"state": "ON", "color_temp": 2700, "color_mode": "color_temp"}
    assert light_state_payload("off", {"brightness": 10}) == {"state": "OFF"}


@pytest.mark.parametrize(
    ("entity_id", "state", "available"),
    [
        ("button.doorbell", "unknown", True),  # never pressed: still usable
        ("input_button.reset", "unknown", True),
        ("scene.evening", "unknown", True),  # never activated: still usable
        ("button.doorbell", "unavailable", False),
        ("scene.evening", "unavailable", False),
        ("sensor.outdoor", "unknown", False),
        ("switch.pump", "unknown", False),
    ],
)
def test_availability_of_never_used_buttons_and_scenes(entity_id, state, available):
    messages = build_state_messages(entity_id, state, {})
    assert messages[-1] == ("availability", "online" if available else "offline")
    if available and entity_id.split(".")[0] in ("button", "input_button", "scene"):
        assert messages == [("availability", "online")]


@pytest.mark.parametrize(
    ("attributes", "expected"),
    [
        ({"color_mode": "hs", "hs_color": (240.0, 100.0), "brightness": 9}, {"color": {"h": 240.0, "s": 100.0}}),
        ({"color_mode": "rgb", "rgb_color": (255, 0, 0)}, {"color": {"r": 255, "g": 0, "b": 0}}),
        ({"color_mode": "white", "brightness": 200}, {"brightness": 200}),
        ({"color_mode": "brightness", "brightness": 10, "effect": "fire"}, {"brightness": 10, "effect": "fire"}),
    ],
)
def test_light_state_other_color_modes(attributes, expected):
    payload = light_state_payload("on", attributes)
    assert payload["state"] == "ON"
    assert payload["color_mode"] == attributes["color_mode"]
    for key, value in expected.items():
        assert payload[key] == value
