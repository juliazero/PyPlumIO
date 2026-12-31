"""Describe confirmed read-only parameters for the legacy ecoMAX 800D layout."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from pyplumio.const import ProductType, UnitOfMeasurement
from pyplumio.parameters import ParameterValues
from pyplumio.structures.product_info import ProductInfo

ATTR_D2_PARAMETERS: Final = "d2_parameters"


@dataclass(frozen=True, slots=True)
class D2ParameterReading:
    """Represent a read-only parameter value and its reported limits."""

    index: int
    value: float
    min_value: float
    max_value: float
    unit_of_measurement: UnitOfMeasurement | None


@dataclass(frozen=True, slots=True)
class _Description:
    """Describe the observed meaning and scaling of a service index."""

    name: str
    unit: UnitOfMeasurement | None = None
    scale: float = 1.0


_CELSIUS = UnitOfMeasurement.CELSIUS
_SECONDS = UnitOfMeasurement.SECONDS

_D2_SERVICE: Final = {
    3: _Description("heating_hysteresis", _CELSIUS),
    11: _Description("ignition_soft_start_time", _SECONDS),
    26: _Description("heating_target_temp", _CELSIUS),
    33: _Description("water_heater_hysteresis", _CELSIUS),
    41: _Description("increase_heating_temp_for_water_heater", _CELSIUS),
    52: _Description("mixer_1_target_temp", _CELSIUS),
    67: _Description("mixer_1_thermostat_reduction", _CELSIUS),
    97: _Description("mixer_1_disable_pump_on_thermostat"),
    102: _Description("mixer_1_valve_travel_time", _SECONDS),
    120: _Description("water_heater_circulation_enabled"),
    142: _Description("mixer_1_deadband", _CELSIUS, 0.1),
    147: _Description("mixer_1_summer_operation"),
}


def read_d2_parameters(
    product: ProductInfo | None, parameters: list[tuple[int, ParameterValues]]
) -> dict[str, D2ParameterReading]:
    """Name verified service readings for the identified product."""
    if (
        product is None
        or product.type != ProductType.ECOMAX_P
        or product.id != 0
        or product.model != "ecoMAX 800D"
    ):
        return {}

    readings = {}
    for index, values in parameters:
        description = _D2_SERVICE.get(index)
        if description is None or not (
            values.min_value <= values.value <= values.max_value
        ):
            continue

        readings[description.name] = D2ParameterReading(
            index=index,
            value=round(values.value * description.scale, 6),
            min_value=round(values.min_value * description.scale, 6),
            max_value=round(values.max_value * description.scale, 6),
            unit_of_measurement=description.unit,
        )

    return readings


__all__ = ("ATTR_D2_PARAMETERS", "D2ParameterReading", "read_d2_parameters")
