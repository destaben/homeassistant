"""Light platform for Tuya Beacon P1 bulbs (local, one-way Bluetooth adverts)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import replace
from functools import partial
from typing import Any, Callable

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
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .codec import CMD_DP_SET, COMPANY_ID, MAX_SEQUENCE, onoff_payload, parse_mac
from .controller import ADVERTISE_SECONDS, BeaconController, Device, SnReplyWatcher
from .mgmt import ControlSocket, adapter_index, add_advertising
from .planner import COLD_K, WARM_K, Calibration, LightState, plan_turn_on, state_from_dict, state_to_dict
from .seqstore import SeqStore
from .validation import check_adapter, check_hue_map, check_local_key, check_mac, check_white_range

_LOGGER = logging.getLogger(__name__)

DOMAIN = "tuya_beacon_p1"
CONF_ADAPTER = "adapter"
CONF_INSTANCE = "instance"
CONF_LOCAL_KEY = "local_key"
CONF_INITIAL_SEQUENCE = "initial_sequence"
CONF_COLOUR_CORRECTION = "colour_correction"
CONF_HUE_MAP = "hue_map"
CONF_WHITE_RANGE = "white_range_kelvin"
CONF_DEFAULT_KELVIN = "default_color_temp_kelvin"
SEQ_FILE = "tuya_beacon_p1.seq.json"
# A new advert replaces the previous one on the same instance. One second on air is enough for one bulb to catch
# a frame, so every frame to a bulb waits until this long after the previous one, across calls too.
FRAME_GAP_SECONDS = 1.0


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
_hue_map = _wrap(check_hue_map)
_white_range = _wrap(check_white_range)


DEVICE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): cv.string,
        probatio.Required(probatio.Secret(CONF_MAC)): _mac,
        probatio.Required(probatio.Secret(CONF_LOCAL_KEY)): _local_key,
        probatio.Optional(CONF_INITIAL_SEQUENCE, default=0): probatio.All(
            probatio.Coerce(int), probatio.Range(min=0, max=MAX_SEQUENCE)
        ),
        probatio.Optional(CONF_COLOUR_CORRECTION, default=True): cv.boolean,
        probatio.Optional(CONF_HUE_MAP, default=[]): _hue_map,
        probatio.Optional(CONF_WHITE_RANGE, default=[WARM_K, COLD_K]): _white_range,
        # the white to assume while nothing is known (first start); clamped to white_range_kelvin; default: warm end
        probatio.Optional(CONF_DEFAULT_KELVIN): probatio.All(probatio.Coerce(int), probatio.Range(min=1000, max=10000)),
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
            Calibration(
                linearise=dev[CONF_COLOUR_CORRECTION],
                hue_map=tuple(tuple(p) for p in dev[CONF_HUE_MAP]),
                warm_k=dev[CONF_WHITE_RANGE][0],
                cold_k=dev[CONF_WHITE_RANGE][1],
            ),
            dev.get(CONF_DEFAULT_KELVIN),
        )
        for dev in config[CONF_DEVICES]
    )


class TuyaBeaconP1Light(LightEntity, RestoreEntity):
    """A P1 RGBCW bulb: on/off, colour (DP 11) and white (DP 3, DP 4). No feedback, so the state is assumed."""

    _attr_assumed_state = True
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.HS, ColorMode.COLOR_TEMP}
    _attr_should_poll = False

    def __init__(
        self, controller: BeaconController, device: Device, calibration: Calibration, default_kelvin: int | None = None
    ) -> None:
        self._controller = controller
        self._device = device
        self._cal = calibration
        self._attr_min_color_temp_kelvin = calibration.warm_k
        self._attr_max_color_temp_kelvin = calibration.cold_k
        self._attr_name = device.name
        self._attr_unique_id = f"{DOMAIN}_{device.mac.hex()}"
        self._attr_is_on = None
        self._attr_brightness = 255
        self._attr_hs_color = (0.0, 0.0)
        self._attr_color_temp_kelvin = max(
            calibration.warm_k, min(calibration.cold_k, default_kelvin or calibration.warm_k)
        )
        self._watcher = SnReplyWatcher(device)
        self._send_lock = asyncio.Lock()   # one change at a time: frames of two calls never interleave
        self._last_frame = 0.0
        self._inflight: asyncio.Future | None = None   # the last frame's send (it can outlive a cancelled call)

    async def async_added_to_hass(self) -> None:
        """Restore the last known state and listen for the bulb's SnReply adverts.

        Home Assistant keeps no colour attributes for a light that is off, so the colour, white and brightness come
        from this entity's extra restore data (a plain switch-on resends them). Nothing is sent at startup.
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
                # clamped: the calibrated range may have changed since the state was saved
                self._attr_color_temp_kelvin = max(
                    self._cal.warm_k, min(self._cal.cold_k, int(attrs[ATTR_COLOR_TEMP_KELVIN]))
                )
        if (extra := await self.async_get_last_extra_data()) is not None:
            is_on = self._attr_is_on   # on/off comes from the restored state above
            self._apply(state_from_dict(extra.as_dict(), self._state(), self._cal))
            self._attr_is_on = is_on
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

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return _StateData(state_to_dict(self._state()))

    def _state(self) -> LightState:
        return LightState(
            bool(self._attr_is_on),
            int(self._attr_brightness or 255),
            str(self._attr_color_mode),
            tuple(self._attr_hs_color or (0.0, 0.0)),
            int(self._attr_color_temp_kelvin or self._cal.warm_k),
        )

    def _apply(self, state: LightState) -> None:
        self._attr_is_on = state.is_on
        self._attr_brightness = state.brightness
        self._attr_color_mode = ColorMode.HS if state.color_mode == "hs" else ColorMode.COLOR_TEMP
        self._attr_hs_color = state.hs_color
        self._attr_color_temp_kelvin = state.color_temp_kelvin

    def _frame_sent(self, state: LightState, fut: asyncio.Future) -> None:
        """Runs when a frame's send finishes, even if the call awaiting it was cancelled meanwhile."""
        if fut.cancelled() or fut.exception() is not None:
            return
        self._last_frame = time.monotonic()
        self._apply(state)
        self.async_write_ha_state()

    async def _async_change(self, make_plan: Callable[[LightState], list[tuple[bytes, LightState]]]) -> None:
        """Plan from the state current under the lock and send each payload as its own advert.

        Frames go FRAME_GAP_SECONDS after the previous frame to this bulb. The entity takes each frame's state once
        that frame is really sent (the send is shielded, so a call cancelled halfway, such as a light show stopping,
        still records a frame that went out), so it shows what the bulb got.
        """
        async with self._send_lock:
            if self._inflight is not None and not self._inflight.done():
                # a cancelled call's frame is still going out: plan from the state it leaves
                try:
                    await asyncio.shield(self._inflight)
                except asyncio.CancelledError:
                    raise
                except Exception:  # already logged by the call that sent it
                    pass
            for payload, state in make_plan(self._state()):
                wait = self._last_frame + FRAME_GAP_SECONDS - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                fut = self.hass.async_add_executor_job(self._controller.send, self._device, CMD_DP_SET, payload)
                fut.add_done_callback(partial(self._frame_sent, state))
                self._inflight = fut
                try:
                    await asyncio.shield(fut)
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # radio, kernel or sequence-store failure
                    _LOGGER.error("Could not send command to %s: %s", self._device.name, err)
                    raise HomeAssistantError(f"Could not send command to {self._device.name}: {err}") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        keys = {k: kwargs[k] for k in (ATTR_BRIGHTNESS, ATTR_HS_COLOR, ATTR_COLOR_TEMP_KELVIN) if k in kwargs}
        await self._async_change(lambda state: plan_turn_on(state, keys, self._cal)[0])

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_change(lambda state: [(onoff_payload(False), replace(state, is_on=False))])


class _StateData(ExtraStoredData):
    """The colour, white and brightness kept across restarts (planner.state_to_dict)."""

    def __init__(self, data: dict) -> None:
        self._data = data

    def as_dict(self) -> dict[str, Any]:
        return self._data
