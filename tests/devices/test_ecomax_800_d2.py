"""Test read-only parameter handling on the observed legacy D2 layout."""

from __future__ import annotations

import pytest

from pyplumio.const import DeviceType, FrameType, ProductType
from pyplumio.devices.ecomax import REQUIRED_KEYS, EcoMAX
from pyplumio.frames.messages import RegulatorDataMessage
from pyplumio.frames.responses import (
    EcomaxParametersResponse,
    EcomaxServiceParametersResponse,
)
from pyplumio.parameters import Parameter, ParameterValues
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
