"""MQTT Mirror: mirror selected entities of one Home Assistant into another over MQTT discovery.

The entities included in the configuration are published with MQTT discovery, so another Home Assistant (typically
behind a Mosquitto bridge) creates them as MQTT entities; the commands it sends back are executed here.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import mqtt
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP, EVENT_STATE_CHANGED
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.helpers.typing import ConfigType

from .config import CONFIG_SCHEMA, MirrorConfig
from .const import DOMAIN, SERVICE_REPUBLISH_ALL, SERVICE_UNPUBLISH_ALL
from .mirror import Mirror

__all__ = ["CONFIG_SCHEMA", "async_setup"]

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    if not await mqtt.async_wait_for_mqtt_client(hass):
        _LOGGER.error("The MQTT integration is not available")
        return False

    mirror = Mirror(hass, MirrorConfig.from_yaml(config[DOMAIN]))
    hass.data[DOMAIN] = mirror
    await mirror.async_load()

    await mirror.subscribe_commands()
    hass.bus.async_listen(EVENT_STATE_CHANGED, mirror.on_state_changed)

    async def publish_all(_event: Event | None = None) -> None:
        if not mirror.paused:
            await mirror.publish_all()

    async def on_stop(_event: Event) -> None:
        await mirror.mark_all_offline()

    if hass.state is CoreState.running:
        hass.async_create_task(publish_all())
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, publish_all)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, on_stop)

    @callback
    def on_mqtt_connection(connected: bool) -> None:
        # The broker may have lost the retained messages (or the bridge reconnected): publish everything again.
        if connected and hass.state is CoreState.running:
            hass.async_create_task(publish_all())

    mqtt.async_subscribe_connection_status(hass, on_mqtt_connection)

    async def unpublish_all(_call: ServiceCall) -> dict[str, Any]:
        return {"cleared_topics": await mirror.unpublish_all()}

    async def republish_all(_call: ServiceCall) -> None:
        mirror.paused = False
        await mirror.publish_all()

    hass.services.async_register(
        DOMAIN, SERVICE_UNPUBLISH_ALL, unpublish_all, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, SERVICE_REPUBLISH_ALL, republish_all)
    return True
