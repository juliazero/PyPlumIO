"""Test the legacy ecoMAX 800 D2 telemetry decoder."""

from __future__ import annotations

import struct

import pytest

from pyplumio.const import ATTR_SENSORS, DeviceState, DeviceType
from pyplumio.frames.messages import RegulatorDataMessage
from pyplumio.structures.ecomax_800_d2 import is_d2_regulator_data
from tests.conftest import load_json_parameters, load_json_test_data


def _frame(message: bytes) -> RegulatorDataMessage:
    """Create a message with the captured legacy header."""
    return RegulatorDataMessage(
        sender=DeviceType.ECOMAX,
        econet_type=29,
        econet_version=7,
        message=message,
    )


@pytest.mark.parametrize(
    ("message", "data"),
    load_json_parameters("messages/ecomax_800_d2.json"),
)
def test_d2_real_telemetry(message, data) -> None:
    """Decode measured fields from privacy-redacted device captures."""
    sensors = _frame(bytes(message)).data[ATTR_SENSORS]
    expected = dict(data)
    mixer = expected.pop("mixer_sensors")[0]
    assert sensors.pop("mixer_sensors")[0] == pytest.approx(mixer)
    assert sensors == pytest.approx(expected)


def test_d2_layout_guard() -> None:
    """Reject frames outside the observed firmware layout."""
    message = bytes(load_json_test_data("messages/ecomax_800_d2.json")[0]["message"])
    frame = _frame(message)
    assert is_d2_regulator_data(frame, message)
    assert not is_d2_regulator_data(frame, message[:-1])
    assert not is_d2_regulator_data(frame, message[:159] + b"\x00" + message[160:])
    frame.sender = DeviceType.ECOSTER
    assert not is_d2_regulator_data(frame, message)
    frame.sender = DeviceType.ECOMAX
    frame.econet_type = 30
    assert not is_d2_regulator_data(frame, message)
    frame.econet_type = 29
    frame.econet_version = 5
    assert not is_d2_regulator_data(frame, message)


def test_d2_unavailable_values() -> None:
    """Omit invalid values without inventing sensor readings."""
    message = bytearray(
        load_json_test_data("messages/ecomax_800_d2.json")[0]["message"]
    )
    message[0] = 99
    message[114:117] = b"\xff\xff\xff"
    struct.pack_into("<f", message, 41, float("nan"))
    struct.pack_into("<f", message, 45, float("inf"))
    struct.pack_into("<f", message, 214, float("nan"))
    sensors = _frame(bytes(message)).data[ATTR_SENSORS]
    assert sensors["state"] == 99
    for key in (
        "upper_buffer_temp",
        "mixer_sensors",
        "heating_target",
        "water_heater_target",
        "fan_power",
        "fan_requested_power",
    ):
        assert key not in sensors


def test_d2_manual_mode_and_mixer_target() -> None:
    """Map the observed manual state and omit an invalid mixer target."""
    message = bytearray(
        load_json_test_data("messages/ecomax_800_d2.json")[0]["message"]
    )
    message[0] = 5
    message[114] = 255
    message[181] = 42
    message[176] = 255
    message[1] |= 0x60
    sensors = _frame(bytes(message)).data[ATTR_SENSORS]
    assert sensors["state"] is DeviceState.MANUAL
    assert "target_temp" not in sensors["mixer_sensors"][0]
    assert "fan_power" not in sensors
    assert "fan_requested_power" not in sensors
    assert "valve_position" not in sensors["mixer_sensors"][0]
    assert sensors["mixer_sensors"][0]["valve_command"] == 0x60
