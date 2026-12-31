"""Test read-only parameter handling on the observed legacy D2 layout."""

from __future__ import annotations

import pytest

from pyplumio.const import DeviceType, FrameType, ProductType, UnitOfMeasurement
from pyplumio.devices.ecomax import REQUIRED_KEYS, EcoMAX
from pyplumio.frames.messages import RegulatorDataMessage
from pyplumio.frames.responses import (
    EcomaxParametersResponse,
    EcomaxServiceParametersResponse,
)
from pyplumio.parameters import Parameter, ParameterValues
from pyplumio.parameters.ecomax_800d import ATTR_D2_PARAMETERS, D2ParameterReading
from pyplumio.structures.ecomax_parameters import ATTR_ECOMAX_PARAMETERS
from pyplumio.structures.ecomax_service_parameters import ATTR_ECOMAX_SERVICE_PARAMETERS
from pyplumio.structures.product_info import ATTR_PRODUCT, ProductInfo
from tests.conftest import load_json_parameters, load_json_test_data


async def _recognize_d2(ecomax: EcoMAX) -> None:
    """Load an actual legacy telemetry fixture into the device handler."""
    message = load_json_test_data("messages/ecomax_800_d2.json")[0]["message"]
    ecomax.handle_frame(
        RegulatorDataMessage(
            sender=DeviceType.ECOMAX,
            econet_type=29,
            econet_version=7,
            message=bytes(message),
        )
    )
    await ecomax.wait_until_done()


@pytest.mark.parametrize(
    ("message", "data"),
    load_json_parameters("responses/ecomax_800_d2_parameters.json"),
)
async def test_d2_parameters_are_raw(ecomax: EcoMAX, message, data) -> None:
    """Preserve captured parameter triples without writable generic mappings."""
    await _recognize_d2(ecomax)
    # A product record alone is not proof of the parameter layout.
    await ecomax.dispatch(
        ATTR_PRODUCT,
        ProductInfo(
            type=ProductType.ECOMAX_P,
            id=0,
            uid="TEST",
            logo=0,
            image=0,
            model="TEST",
        ),
    )
    frame: EcomaxParametersResponse | EcomaxServiceParametersResponse
    if data["kind"] == "standard":
        frame = EcomaxParametersResponse(message=bytes(message))
        key = ATTR_ECOMAX_PARAMETERS
    else:
        frame = EcomaxServiceParametersResponse(message=bytes(message))
        key = ATTR_ECOMAX_SERVICE_PARAMETERS

    expected = [
        (index, ParameterValues(value, minimum, maximum))
        for index, value, minimum, maximum in data["rows"]
    ]
    assert frame.data[key] == expected
    ecomax.handle_frame(frame)
    await ecomax.wait_until_done()
    assert ecomax.get_nowait(key) == expected
    assert not any(isinstance(value, Parameter) for value in ecomax.data.values())


async def test_d2_setup_only_requests_known_tables(ecomax: EcoMAX) -> None:
    """Keep automatic setup limited to identification and observed reads."""
    await _recognize_d2(ecomax)
    assert {
        key.provided_by
        for key in REQUIRED_KEYS
        if ecomax._should_request_setup_key(key)
    } == {
        FrameType.REQUEST_UID,
        FrameType.REQUEST_ECOMAX_PARAMETERS,
        FrameType.REQUEST_ECOMAX_SERVICE_PARAMETERS,
        FrameType.REQUEST_ALERTS,
    }


async def test_verified_d2_readings(ecomax: EcoMAX) -> None:
    """Expose named readings with bounds and units, not writable parameters."""
    await _recognize_d2(ecomax)
    await ecomax.dispatch(
        ATTR_PRODUCT,
        ProductInfo(
            type=ProductType.ECOMAX_P,
            id=0,
            uid="TEST",
            logo=0,
            image=0,
            model="ecoMAX 800D",
        ),
    )
    fixture = load_json_test_data("responses/ecomax_800_d2_parameters.json")[1]
    frame = EcomaxServiceParametersResponse(message=bytes(fixture["message"]))
    ecomax.handle_frame(frame)
    await ecomax.wait_until_done()
    celsius = UnitOfMeasurement.CELSIUS
    seconds = UnitOfMeasurement.SECONDS
    assert ecomax.get_nowait(ATTR_D2_PARAMETERS) == {
        "heating_hysteresis": D2ParameterReading(3, 2, 1, 10, celsius),
        "ignition_soft_start_time": D2ParameterReading(11, 10, 0, 255, seconds),
        "heating_target_temp": D2ParameterReading(26, 80, 55, 88, celsius),
        "water_heater_hysteresis": D2ParameterReading(33, 5, 1, 15, celsius),
        "increase_heating_temp_for_water_heater": D2ParameterReading(
            41, 5, 2, 15, celsius
        ),
        "mixer_1_target_temp": D2ParameterReading(52, 45, 20, 85, celsius),
        "mixer_1_thermostat_reduction": D2ParameterReading(67, 1, 0, 20, celsius),
        "mixer_1_disable_pump_on_thermostat": D2ParameterReading(97, 1, 0, 1, None),
        "mixer_1_valve_travel_time": D2ParameterReading(102, 140, 10, 255, seconds),
        "water_heater_circulation_enabled": D2ParameterReading(120, 0, 0, 1, None),
        "mixer_1_deadband": D2ParameterReading(142, 0.5, 0, 4, celsius),
        "mixer_1_summer_operation": D2ParameterReading(147, 0, 0, 1, None),
    }
    assert not any(isinstance(value, Parameter) for value in ecomax.data.values())
    await ecomax.dispatch(
        ATTR_ECOMAX_SERVICE_PARAMETERS,
        [(3, ParameterValues(99, 1, 10)), (999, ParameterValues(1, 0, 2))],
    )
    assert ecomax.get_nowait(ATTR_D2_PARAMETERS) == {}


@pytest.mark.parametrize(
    ("product_type", "product_id", "model"),
    [
        (ProductType.ECOMAX_I, 0, "ecoMAX 800D"),
        (ProductType.ECOMAX_P, 1, "ecoMAX 800D"),
        (ProductType.ECOMAX_P, 0, "ecoMAX 800D2"),
    ],
)
async def test_unmatched_d2_product(
    ecomax: EcoMAX, product_type, product_id, model
) -> None:
    """Do not name readings for an unverified product identity."""
    await _recognize_d2(ecomax)
    params = [(3, ParameterValues(2, 1, 10))]
    await ecomax.dispatch(ATTR_ECOMAX_SERVICE_PARAMETERS, params)
    assert ecomax.get_nowait(ATTR_D2_PARAMETERS) == {}
    await ecomax.dispatch(
        ATTR_PRODUCT,
        ProductInfo(
            type=product_type, id=product_id, model=model, uid="TEST", logo=0, image=0
        ),
    )
    await ecomax.dispatch(ATTR_ECOMAX_SERVICE_PARAMETERS, params)
    assert ecomax.get_nowait(ATTR_D2_PARAMETERS) == {}
