"""Test routing legacy D2 panel alert pages without enabling other panel frames."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from pyplumio.const import DeviceType
from pyplumio.devices.ecomax import EcoMAX
from pyplumio.frames.messages import RegulatorDataMessage
from pyplumio.frames.responses import AlertsResponse
from pyplumio.protocol import AsyncProtocol
from pyplumio.stream import FrameReader, FrameWriter
from pyplumio.structures.alerts import ATTR_ALERTS, ATTR_TOTAL_ALERTS
from tests.conftest import load_json_parameters, load_json_test_data


def _panel(message: bytes, **kwargs) -> AlertsResponse:
    """Create a frame matching the captured legacy panel address and header."""
    return AlertsResponse(
        **{
            "sender": DeviceType.PANEL,
            "recipient": DeviceType.ALL,
            "econet_type": 30,
            "econet_version": 7,
            "message": message,
            **kwargs,
        }
    )


async def _read(frame: AlertsResponse) -> AlertsResponse | None:
    """Pass an encoded alert frame through the actual frame reader."""
    reader = asyncio.StreamReader()
    reader.feed_data(frame.raw_bytes)
    result = await FrameReader(reader).read()
    assert result is None or isinstance(result, AlertsResponse)
    return result


@pytest.mark.parametrize(
    ("message", "data"),
    load_json_parameters("responses/d2_panel_alerts.json"),
)
async def test_panel_alert_page(message, data) -> None:
    """Decode captured page layout and alert codes with anonymized times."""
    frame = await _read(_panel(bytes(message)))
    assert frame is not None
    assert frame.sender is DeviceType.PANEL
    assert frame.data[ATTR_TOTAL_ALERTS] == data["total_alerts"]
    assert [int(alert.code) for alert in frame.data[ATTR_ALERTS]] == data["codes"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"recipient": DeviceType.ECONET},
        {"econet_type": 29},
        {"econet_version": 5},
        {"message": b"\x00"},
        {"message": bytes([21, 0, 0])},
        {"message": bytes([20, 19, 2]) + bytes(18)},
        {"message": bytes([20, 0, 11]) + bytes(99)},
        {"message": bytes([20, 0, 10])},
    ],
)
async def test_invalid_panel_alert_page(kwargs) -> None:
    """Keep rejecting unsupported panel frames and invalid alert pages."""
    message = bytes(load_json_test_data("responses/d2_panel_alerts.json")[0]["message"])
    assert await _read(_panel(**{"message": message, **kwargs})) is None


async def test_panel_alerts_only_after_d2_telemetry() -> None:
    """Route pages to ecoMAX only after the observed D2 layout is recognized."""
    data = load_json_test_data("responses/d2_panel_alerts.json")
    first = _panel(bytes(data[0]["message"]))
    second = _panel(bytes(data[1]["message"]))
    telemetry = load_json_test_data("messages/ecomax_800_d2.json")[0]["message"]
    d2 = RegulatorDataMessage(
        sender=DeviceType.ECOMAX,
        econet_type=29,
        econet_version=7,
        message=bytes(telemetry),
    )
    other = RegulatorDataMessage(sender=DeviceType.ECOMAX, message=b"\x00\x00\x00\x02")
    protocol = AsyncProtocol()
    writer = AsyncMock(spec=FrameWriter)
    reader = AsyncMock(spec=FrameReader)
    frames = iter([first, d2, first, second, other, first])

    async def read_next():
        """End the local replay without opening any real connection."""
        frame = next(frames, None)
        if frame is None:
            protocol.connected.clear()
        return frame

    reader.read.side_effect = read_next
    with patch.object(EcoMAX, "on_event_connected", new_callable=AsyncMock):
        device = await protocol._get_device_entry(DeviceType.ECOMAX)
        observed = []

        async def collect(alerts):
            """Collect each alert page dispatched by the existing device."""
            observed.append([int(alert.code) for alert in alerts])

        device.subscribe(ATTR_ALERTS, collect)
        protocol.connected.set()
        await protocol.frame_handler(reader, writer)
        await device.wait_until_done()
        assert observed == [data[0]["data"]["codes"], data[1]["data"]["codes"]]
        assert protocol.get_nowait("panel", None) is None
        writer.write.assert_not_awaited()
        await device.shutdown()
        await protocol.shutdown()


async def test_panel_routing_does_not_send_requests() -> None:
    """Do not reply to a panel frame even if passed directly to the handler."""
    protocol = AsyncProtocol()
    writer = AsyncMock(spec=FrameWriter)
    frame = RegulatorDataMessage(sender=DeviceType.PANEL, message=b"")
    assert await protocol._handle_received_frame(frame, writer, True)
    assert protocol.get_nowait("panel", None) is None
    writer.write.assert_not_awaited()
