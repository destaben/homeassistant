"""Light platform for Tuya Beacon P1 bulbs (local, one-way Bluetooth adverts)."""

from __future__ import annotations

import logging
from typing import Any

import probatio  # Home Assistant's schema library (voluptuous is an alias of it)

from homeassistant.components.light import PLATFORM_SCHEMA as LIGHT_PLATFORM_SCHEMA
from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.const import CONF_DEVICES, CONF_MAC, CONF_NAME, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .codec import CMD_DP_SET, MAX_SEQUENCE, onoff_payload, parse_mac
from .controller import ADVERTISE_SECONDS, BeaconController, Device
from .mgmt import ControlSocket, adapter_index, add_advertising
from .seqstore import SeqStore

_LOGGER = logging.getLogger(__name__)

DOMAIN = "tuya_beacon_p1"
CONF_ADAPTER = "adapter"
CONF_INSTANCE = "instance"
CONF_LOCAL_KEY = "local_key"
CONF_INITIAL_SEQUENCE = "initial_sequence"
SEQ_FILE = "tuya_beacon_p1.seq.json"


def _mac(value: Any) -> str:
    text = cv.string(value)
    try:
        parse_mac(text)
    except ValueError:
        raise probatio.Invalid("invalid MAC address") from None
    return text.upper()


def _local_key(value: Any) -> str:
    # Never echo the value: the key is a secret (the schema key is also wrapped in Secret).
    if not isinstance(value, str) or len(value) != 16 or not value.isascii():
        raise probatio.Invalid("local_key must be exactly 16 ASCII characters (quote it in secrets.yaml)")
    return value


def _adapter(value: Any) -> str:
    text = cv.string(value)
    try:
        adapter_index(text)
    except ValueError as err:
        raise probatio.Invalid(str(err)) from err
    return text


DEVICE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): cv.string,
        probatio.Required(probatio.Secret(CONF_MAC)): _mac,
        probatio.Required(probatio.Secret(CONF_LOCAL_KEY)): _local_key,
        probatio.Optional(CONF_INITIAL_SEQUENCE, default=0): probatio.All(
            probatio.Coerce(int), probatio.Range(min=0, max=MAX_SEQUENCE)
        ),
    }
)

PLATFORM_SCHEMA = LIGHT_PLATFORM_SCHEMA.extend(
    {
        probatio.Optional(CONF_ADAPTER, default="hci0"): _adapter,
        probatio.Optional(CONF_INSTANCE, default=5): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=5)),
        probatio.Required(CONF_DEVICES): probatio.All(cv.ensure_list, [DEVICE_SCHEMA]),
    }
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up P1 lights from YAML."""
    index = adapter_index(config[CONF_ADAPTER])
    instance = config[CONF_INSTANCE]

    def advertise(frame: bytes) -> None:
        add_advertising(ControlSocket, index, instance, frame, ADVERTISE_SECONDS)

    controller = BeaconController(SeqStore(hass.config.path(".storage", SEQ_FILE)), advertise)
    async_add_entities(
        TuyaBeaconP1Light(
            controller,
            Device(
                name=dev[CONF_NAME],
                mac=parse_mac(dev[CONF_MAC]),
                key=dev[CONF_LOCAL_KEY].encode("ascii"),
                initial_sequence=dev[CONF_INITIAL_SEQUENCE],
            ),
        )
        for dev in config[CONF_DEVICES]
    )


class TuyaBeaconP1Light(LightEntity, RestoreEntity):
    """An on/off P1 bulb. There is no feedback, so the state is assumed."""

    _attr_assumed_state = True
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_should_poll = False

    def __init__(self, controller: BeaconController, device: Device) -> None:
        self._controller = controller
        self._device = device
        self._attr_name = device.name
        self._attr_unique_id = f"{DOMAIN}_{device.mac.hex()}"
        self._attr_is_on = None

    async def async_added_to_hass(self) -> None:
        """Restore the last known state; nothing is sent at startup."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON

    async def _async_switch(self, on: bool) -> None:
        try:
            await self.hass.async_add_executor_job(
                self._controller.send, self._device, CMD_DP_SET, onoff_payload(on)
            )
        except Exception as err:  # radio, kernel or sequence-store failure
            raise HomeAssistantError(f"Could not send command to {self._device.name}: {err}") from err
        self._attr_is_on = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_switch(False)
