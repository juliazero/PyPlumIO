"""Decode the observed legacy ecoMAX 800 D2 regulator data layout."""

from __future__ import annotations

from enum import IntEnum, unique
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
    ATTR_MODULES,
    ATTR_PUMP,
    ATTR_STATE,
    ATTR_TARGET_TEMP,
    ATTR_UPPER_BUFFER_TEMP,
    ATTR_WATER_HEATER_PUMP,
    ATTR_WATER_HEATER_TARGET,
    ATTR_WATER_HEATER_TEMP,
    ConnectedModules,
)

ATTR_D2_MESSAGE_CODE: Final = "d2_message_code"
ATTR_FAN_REQUESTED_POWER: Final = "fan_requested_power"
ATTR_VALVE_POSITION: Final = "valve_position"
ATTR_VALVE_COMMAND: Final = "valve_command"
ATTR_THERMOSTAT_DEMAND: Final = "thermostat_demand"


@unique
class MixerValveCommand(IntEnum):
    """Represent the controller's valve output command, not motor feedback."""

    STOP = 0
    OPEN = 0x20
    CLOSE = 0x40


# Offsets are relative to the frame payload, excluding the eight-byte header.
D2_ECONET_TYPE: Final = 29
D2_ECONET_VERSION: Final = 7
D2_MAX_TARGET: Final = 100
D2_MAX_FAN_POWER: Final = 100
D2_MAX_VALVE_POSITION: Final = 100
D2_VALVE_COMMAND_MASK: Final = 0x60
D2_VALVE_COMMANDS: Final = {int(command): command for command in MixerValveCommand}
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
        ATTR_THERMOSTAT_DEMAND: not bool(message[132] & 2),
        ATTR_VALVE_COMMAND: D2_VALVE_COMMANDS.get(
            message[1] & D2_VALVE_COMMAND_MASK, message[1] & D2_VALVE_COMMAND_MASK
        ),
    }
    if message[114] <= D2_MAX_TARGET:
        mixer[ATTR_TARGET_TEMP] = message[114]

    if message[176] <= D2_MAX_VALVE_POSITION:
        mixer[ATTR_VALVE_POSITION] = message[176]

    sensors[ATTR_MIXER_SENSORS] = {0: mixer}
    sensors[ATTR_MIXERS_CONNECTED] = 1


def _decode_fan_power(message: bytes, sensors: dict[str, Any]) -> None:
    """Distinguish retained fan request from the effective output command."""
    fan_power = Float.from_bytes(message, 214).value
    if 0 <= fan_power <= D2_MAX_FAN_POWER and int(fan_power) == message[181]:
        sensors[ATTR_FAN_REQUESTED_POWER] = fan_power
        if sensors[ATTR_FAN]:
            sensors[ATTR_FAN_POWER] = fan_power

    if not sensors[ATTR_FAN]:
        sensors[ATTR_FAN_POWER] = 0.0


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

    _decode_fan_power(message, sensors)
    sensors[ATTR_D2_MESSAGE_CODE] = message[156]
    # The firmware discriminator matches the observed module A version.
    sensors[ATTR_MODULES] = ConnectedModules(module_a="3.31.18.P1")

    _decode_mixer(message, sensors)
    data[ATTR_SENSORS] = sensors


__all__ = (
    "ATTR_D2_MESSAGE_CODE",
    "ATTR_FAN_REQUESTED_POWER",
    "ATTR_THERMOSTAT_DEMAND",
    "ATTR_VALVE_COMMAND",
    "ATTR_VALVE_POSITION",
    "MixerValveCommand",
    "decode_d2_regulator_data",
    "is_d2_regulator_data",
)
