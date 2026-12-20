"""Light platform for Tuya Beacon P1 bulbs (local, one-way Bluetooth adverts)."""

from __future__ import annotations

import logging
from typing import Any

import probatio  # Home Assistant's schema library (voluptuous is an alias of it)

from homeassistant.components import bluetooth
from homeassistant.components.light import PLATFORM_SCHEMA as LIGHT_PLATFORM_SCHEMA
from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.const import CONF_DEVICES, CONF_MAC, CONF_NAME, STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .codec import CMD_DP_SET, COMPANY_ID, MAX_SEQUENCE, onoff_payload, parse_mac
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
        self._watcher = SnReplyWatcher(device)

    async def async_added_to_hass(self) -> None:
        """Restore the last known state and listen for the bulb's SnReply adverts.

        Nothing is sent at startup.
        """
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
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

    async def _async_switch(self, on: bool) -> None:
        try:
            await self.hass.async_add_executor_job(
                self._controller.send, self._device, CMD_DP_SET, onoff_payload(on)
            )
        except Exception as err:  # radio, kernel or sequence-store failure
            _LOGGER.error("Could not send command to %s: %s", self._device.name, err)
            raise HomeAssistantError(f"Could not send command to {self._device.name}: {err}") from err
        self._attr_is_on = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_switch(False)
