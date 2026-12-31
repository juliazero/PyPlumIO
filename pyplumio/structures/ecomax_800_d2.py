"""Decode the observed legacy ecoMAX 800 D2 regulator data layout."""

from __future__ import annotations

import math
from typing import Any, Final

from pyplumio.const import ATTR_SENSORS, DeviceState, DeviceType
from pyplumio.data_types import Float
from pyplumio.frames import Frame
from pyplumio.structures.sensor_data import (
    ATTR_CIRCULATION_PUMP,
    ATTR_CURRENT_TEMP,
    ATTR_EXHAUST_TEMP,
    ATTR_FAN,
    ATTR_FAN_POWER,
    ATTR_HEATING_PUMP,
    ATTR_HEATING_TARGET,
    ATTR_HEATING_TEMP,
    ATTR_MIXER_SENSORS,
    ATTR_MIXERS_CONNECTED,
    ATTR_PUMP,
    ATTR_STATE,
    ATTR_TARGET_TEMP,
    ATTR_UPPER_BUFFER_TEMP,
    ATTR_WATER_HEATER_PUMP,
    ATTR_WATER_HEATER_TARGET,
    ATTR_WATER_HEATER_TEMP,
)

# Offsets are relative to the frame payload, excluding the eight-byte header.
D2_ECONET_TYPE: Final = 29
D2_ECONET_VERSION: Final = 7
D2_MAX_TARGET: Final = 100
D2_MAX_FAN_POWER: Final = 100
D2_PAYLOAD_SIZE: Final = 332
D2_FIRMWARE: Final = bytes.fromhex("031f125001")
D2_STATES: Final = {
    1: DeviceState.KINDLING,
    2: DeviceState.OFF,
    3: DeviceState.WORKING,
    5: DeviceState.MANUAL,
}
D2_TEMPERATURES: Final = (
    (ATTR_UPPER_BUFFER_TEMP, 41),
    (ATTR_HEATING_TEMP, 49),
    (ATTR_WATER_HEATER_TEMP, 53),
    (ATTR_EXHAUST_TEMP, 61),
)
D2_OUTPUTS: Final = (
    (ATTR_FAN, 1),
    (ATTR_CIRCULATION_PUMP, 2),
    (ATTR_HEATING_PUMP, 4),
    (ATTR_WATER_HEATER_PUMP, 8),
)


def is_d2_regulator_data(frame: Frame, message: bytes) -> bool:
    """Recognize the captured D2 firmware layout conservatively."""
    return (
        frame.sender == DeviceType.ECOMAX
        and frame.econet_type == D2_ECONET_TYPE
        and frame.econet_version == D2_ECONET_VERSION
        and len(message) == D2_PAYLOAD_SIZE
        and message[159:164] == D2_FIRMWARE
    )


def _temperature(message: bytes, offset: int) -> float | None:
    """Return a finite captured temperature."""
    value = Float.from_bytes(message, offset).value
    return value if math.isfinite(value) else None


def _decode_mixer(message: bytes, sensors: dict[str, Any]) -> None:
    """Decode the confirmed first mixer data."""
    temperature = _temperature(message, 45)
    if temperature is None:
        return

    mixer: dict[str, Any] = {
        ATTR_CURRENT_TEMP: temperature,
        ATTR_PUMP: bool(message[1] & 16),
    }
    if message[114] <= D2_MAX_TARGET:
        mixer[ATTR_TARGET_TEMP] = message[114]

    sensors[ATTR_MIXER_SENSORS] = {0: mixer}
    sensors[ATTR_MIXERS_CONNECTED] = 1


def decode_d2_regulator_data(message: bytes, data: dict[str, Any]) -> None:
    """Decode confirmed D2 telemetry using the existing sensor event."""
    sensors: dict[str, Any] = {ATTR_STATE: D2_STATES.get(message[0], message[0])}
    for key, mask in D2_OUTPUTS:
        sensors[key] = bool(message[1] & mask)

    for key, offset in D2_TEMPERATURES:
        if (value := _temperature(message, offset)) is not None:
            sensors[key] = value

    for key, offset in ((ATTR_HEATING_TARGET, 115), (ATTR_WATER_HEATER_TARGET, 116)):
        if message[offset] <= D2_MAX_TARGET:
            sensors[key] = message[offset]

    fan_power = Float.from_bytes(message, 214).value
    if not sensors[ATTR_FAN]:
        sensors[ATTR_FAN_POWER] = 0.0
    elif 0 <= fan_power <= D2_MAX_FAN_POWER and int(fan_power) == message[181]:
        sensors[ATTR_FAN_POWER] = fan_power

    _decode_mixer(message, sensors)
    data[ATTR_SENSORS] = sensors


__all__ = ("decode_d2_regulator_data", "is_d2_regulator_data")
