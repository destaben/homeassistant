"""Light platform for Tuya Beacon P1 bulbs (local, one-way Bluetooth adverts)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import probatio  # Home Assistant's schema library (voluptuous is an alias of it)

from homeassistant.components import bluetooth
from homeassistant.components.light import PLATFORM_SCHEMA as LIGHT_PLATFORM_SCHEMA
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.const import CONF_DEVICES, CONF_MAC, CONF_NAME, STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .codec import (
    CMD_DP_SET,
    COMPANY_ID,
    MAX_SEQUENCE,
    bright_payload,
    brightness_to_percent,
    brightness_to_permille,
    hsv_payload,
    kelvin_to_temp,
    onoff_payload,
    parse_mac,
    temp_payload,
)
from .controller import ADVERTISE_SECONDS, BeaconController, Device, SnReplyWatcher
from .mgmt import ControlSocket, adapter_index, add_advertising
from .seqstore import SeqStore
from .validation import check_adapter, check_local_key, check_mac

_LOGGER = logging.getLogger(__name__)

DOMAIN = "tuya_beacon_p1"
CONF_ADAPTER = "adapter"
CONF_INSTANCE = "instance"
CONF_LOCAL_KEY = "local_key"
CONF_INITIAL_SEQUENCE = "initial_sequence"
SEQ_FILE = "tuya_beacon_p1.seq.json"
# A new advert replaces the previous one on the same instance: leave the bulb time to catch each frame.
FRAME_GAP_SECONDS = 1.0
WARM_K, COLD_K = 2700, 6500


def _wrap(check):
    """Turn a validation.check_* ValueError into a schema error (messages never echo values)."""

    def validator(value: Any) -> str:
        try:
            return check(value)
        except ValueError as err:
            raise probatio.Invalid(str(err)) from None

    return validator


_mac = _wrap(check_mac)
_local_key = _wrap(check_local_key)
_adapter = _wrap(check_adapter)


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
    """A P1 RGBCW bulb: on/off, colour (DP 11) and white (DP 3, DP 4). No feedback, so the state is assumed."""

    _attr_assumed_state = True
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.HS, ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = WARM_K
    _attr_max_color_temp_kelvin = COLD_K
    _attr_should_poll = False

    def __init__(self, controller: BeaconController, device: Device) -> None:
        self._controller = controller
        self._device = device
        self._attr_name = device.name
        self._attr_unique_id = f"{DOMAIN}_{device.mac.hex()}"
        self._attr_is_on = None
        self._attr_brightness = 255
        self._attr_hs_color = (0.0, 0.0)
        self._attr_color_temp_kelvin = WARM_K
        self._watcher = SnReplyWatcher(device)

    async def async_added_to_hass(self) -> None:
        """Restore the last known state and listen for the bulb's SnReply adverts.

        Nothing is sent at startup.
        """
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
            attrs = last.attributes
            if attrs.get("color_mode") in (ColorMode.HS, ColorMode.COLOR_TEMP):
                self._attr_color_mode = ColorMode(attrs["color_mode"])
            if attrs.get(ATTR_BRIGHTNESS):
                self._attr_brightness = int(attrs[ATTR_BRIGHTNESS])
            if attrs.get(ATTR_HS_COLOR):
                self._attr_hs_color = tuple(attrs[ATTR_HS_COLOR])
            if attrs.get(ATTR_COLOR_TEMP_KELVIN):
                self._attr_color_temp_kelvin = int(attrs[ATTR_COLOR_TEMP_KELVIN])
        self.async_on_remove(
            bluetooth.async_register_callback(
                self.hass,
                self._async_on_advert,
                bluetooth.BluetoothCallbackMatcher(address=self._device.mac.hex(":").upper(), connectable=False),
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )

    @callback
    def _async_on_advert(
        self, service_info: bluetooth.BluetoothServiceInfoBleak, change: bluetooth.BluetoothChange
    ) -> None:
        """A rejected command comes back as an SnReply: resync and resend it once."""
        payload = service_info.manufacturer_data.get(COMPANY_ID)
        if payload is None or (accepted := self._watcher.feed(payload)) is None:
            return
        self.hass.async_create_task(self._async_resync(accepted), eager_start=False)

    async def _async_resync(self, accepted: int) -> None:
        try:
            await self.hass.async_add_executor_job(self._controller.handle_sn_reply, self._device, accepted)
        except Exception as err:  # radio, kernel or sequence-store failure
            _LOGGER.error("Could not resync %s: %s", self._device.name, err)

    async def _async_send(self, payloads: list[bytes]) -> None:
        """Send DP payloads one advert at a time, FRAME_GAP_SECONDS apart."""
        for i, payload in enumerate(payloads):
            if i:
                await asyncio.sleep(FRAME_GAP_SECONDS)
            try:
                await self.hass.async_add_executor_job(self._controller.send, self._device, CMD_DP_SET, payload)
            except Exception as err:  # radio, kernel or sequence-store failure
                _LOGGER.error("Could not send command to %s: %s", self._device.name, err)
                raise HomeAssistantError(f"Could not send command to {self._device.name}: {err}") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        payloads = [] if self._attr_is_on else [onoff_payload(True)]
        brightness = kwargs.get(ATTR_BRIGHTNESS, self._attr_brightness or 255)
        if ATTR_HS_COLOR in kwargs:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = tuple(kwargs[ATTR_HS_COLOR])
            payloads.append(hsv_payload(*self._attr_hs_color, brightness_to_percent(brightness)))
        elif ATTR_COLOR_TEMP_KELVIN in kwargs:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = int(kwargs[ATTR_COLOR_TEMP_KELVIN])
            payloads.append(temp_payload(kelvin_to_temp(self._attr_color_temp_kelvin, WARM_K, COLD_K)))
            payloads.append(bright_payload(brightness_to_permille(brightness)))
        elif ATTR_BRIGHTNESS in kwargs:
            if self._attr_color_mode == ColorMode.HS:
                payloads.append(hsv_payload(*self._attr_hs_color, brightness_to_percent(brightness)))
            else:
                payloads.append(bright_payload(brightness_to_permille(brightness)))
        if not payloads:   # already on, nothing to change: repeat the switch (the bulb may have missed it)
            payloads = [onoff_payload(True)]
        await self._async_send(payloads)
        self._attr_is_on = True
        self._attr_brightness = brightness
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send([onoff_payload(False)])
        self._attr_is_on = False
        self.async_write_ha_state()
