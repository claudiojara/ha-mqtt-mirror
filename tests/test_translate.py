"""Unit tests for the pure translation helpers."""

import pytest

from custom_components.mqtt_mirror.translate import build_state_messages, command_to_service, light_state_payload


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
