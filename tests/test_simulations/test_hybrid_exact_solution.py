"""
Hybrid motor against the exact solution of a circular port at constant oxidizer flow.

With only the port wall burning, the regression rate law integrates to

    R(t)^(2n + 1) = R(0)^(2n + 1) + (2n + 1) a (oxidizer mass flow / pi)^n t

where R is the port radius, and a and n are the regression rate coefficient and
exponent.
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
import pytest

import machwave.common.fluid_state as fluid_state_models
import machwave.models.grain as grain_models
import machwave.models.motors as motors_models
import machwave.models.thrust_chamber as thrust_chamber_models
import machwave.simulation as machwave_simulation
from tests.factories import (
    CombustionChamberFactory,
    HybridMotorFactory,
    HybridMotorThrustChamberFactory,
    HybridPropellantFactory,
    HydroxylTerminatedPolybutadieneComponentFactory,
    InjectorFactory,
    NozzleFactory,
    PropellantLineFactory,
    RegulatedTankFactory,
    SingleLinePressureFedFeedSystemFactory,
    SinglePortGrainSegmentFactory,
)
from tests.test_simulations.conftest import run_simulation

OXIDIZER_MASS_FLOW = 0.5
BURN_TIME = 20.0
FUEL_DENSITY = 920.0
REGRESSION_RATE_COEFFICIENT = 1.87e-4
REGRESSION_RATE_EXPONENT = 0.347

GRAIN_LENGTH = 0.45
INITIAL_PORT_RADIUS = 0.02

# at the default grid and a 0.01 s step, the port radius and the fuel consumed are
# within 0.007% and the mixture ratio, which reads the grain tables, within 0.02%
DISCRETIZATION_TOLERANCE = 5e-4


class ConstantFlowElement(thrust_chamber_models.InjectorElement):
    """Injector element whose flow ignores the chamber pressure."""

    def get_mass_flow(
        self,
        *,
        inlet: fluid_state_models.FluidState,
        chamber_pressure: float,
    ) -> float:
        return OXIDIZER_MASS_FLOW


def _build_motor(burn_time: float) -> motors_models.HybridMotor:
    return HybridMotorFactory.build(
        grain=grain_models.Grain(
            segments=[
                SinglePortGrainSegmentFactory.build(
                    length=GRAIN_LENGTH,
                    outer_diameter=0.1,
                    port_diameter=2 * INITIAL_PORT_RADIUS,
                )
            ]
        ),
        propellant=HybridPropellantFactory.build(
            solid_components=[
                HydroxylTerminatedPolybutadieneComponentFactory.build(
                    density=FUEL_DENSITY
                )
            ],
            regression_rate_coefficient=REGRESSION_RATE_COEFFICIENT,
            regression_rate_exponent=REGRESSION_RATE_EXPONENT,
            min_fluid_mass_flux=0.0,
            max_fluid_mass_flux=500.0,
        ),
        thrust_chamber=HybridMotorThrustChamberFactory.build(
            nozzle=NozzleFactory.build(
                throat_diameter=0.024,
                divergent_angle=15,
                expansion_ratio=(50 / 24) ** 2,
            ),
            injector=InjectorFactory.build(
                elements={
                    "oxidizer": ConstantFlowElement(
                        discharge_coefficient=1.0, area=1e-5
                    )
                }
            ),
            combustion_chamber=CombustionChamberFactory.build(
                inner_diameter=0.102, internal_length=0.5
            ),
        ),
        feed_system=SingleLinePressureFedFeedSystemFactory.build(
            line=PropellantLineFactory.build(
                name="oxidizer",
                tank=RegulatedTankFactory.build(
                    volume=0.02, initial_fluid_mass=OXIDIZER_MASS_FLOW * burn_time
                ),
            )
        ),
    )


def _run(
    motor: motors_models.HybridMotor, *, time_step: float
) -> machwave_simulation.SimulationResult:
    return run_simulation(
        motor,
        machwave_simulation.InternalBallisticsSimulationParams(
            d_t=time_step, igniter_pressure=2e6, external_pressure=1e5
        ),
    )


def _get_exact_port_radius(
    time: float | npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    power = 2 * REGRESSION_RATE_EXPONENT + 1
    growth = (
        power
        * REGRESSION_RATE_COEFFICIENT
        * (OXIDIZER_MASS_FLOW / math.pi) ** REGRESSION_RATE_EXPONENT
        * np.asarray(time)
    )
    return (INITIAL_PORT_RADIUS**power + growth) ** (1 / power)


@pytest.fixture(scope="module")
def full_burn():
    return _run(_build_motor(BURN_TIME), time_step=0.01)


def test_port_radius_follows_the_exact_solution(full_burn) -> None:
    is_burning = full_burn.time <= full_burn.burn_time

    assert full_burn.burn_time == pytest.approx(BURN_TIME)
    np.testing.assert_allclose(
        INITIAL_PORT_RADIUS + full_burn.web[is_burning],
        _get_exact_port_radius(full_burn.time[is_burning]),
        rtol=DISCRETIZATION_TOLERANCE,
    )


def test_fuel_consumed_matches_the_exact_solution(full_burn) -> None:
    port_area_growth = math.pi * (
        _get_exact_port_radius(BURN_TIME) ** 2 - INITIAL_PORT_RADIUS**2
    )

    assert full_burn.solid_mass[0] - full_burn.solid_mass[-1] == pytest.approx(
        FUEL_DENSITY * GRAIN_LENGTH * port_area_growth, rel=DISCRETIZATION_TOLERANCE
    )


def test_mixture_ratio_follows_the_exact_solution(full_burn) -> None:
    is_burning = full_burn.time < full_burn.burn_time
    port_radius = _get_exact_port_radius(full_burn.time[is_burning])
    oxidizer_mass_flux = OXIDIZER_MASS_FLOW / (math.pi * port_radius**2)
    fuel_mass_flow = (
        FUEL_DENSITY
        * (2 * math.pi * port_radius * GRAIN_LENGTH)
        * REGRESSION_RATE_COEFFICIENT
        * oxidizer_mass_flux**REGRESSION_RATE_EXPONENT
    )

    np.testing.assert_allclose(
        full_burn.oxidizer_to_fuel_ratio[is_burning],
        OXIDIZER_MASS_FLOW / fuel_mass_flow,
        rtol=DISCRETIZATION_TOLERANCE,
    )


def test_port_radius_converges_at_first_order_in_the_time_step() -> None:
    burn_time = 2.0
    motor = _build_motor(burn_time)
    final_webs = [
        _run(motor, time_step=time_step).web[-1]
        for time_step in (0.01, 0.005, 0.0025, 0.00125)
    ]

    # differences between levels cancel the fixed error of the grain tables
    differences = np.diff(final_webs)
    observed_orders = np.log2(differences[:-1] / differences[1:])
    # the higher order terms leave less than 0.001 at these steps
    np.testing.assert_allclose(observed_orders, 1.0, atol=0.01)
    assert INITIAL_PORT_RADIUS + final_webs[-1] == pytest.approx(
        _get_exact_port_radius(burn_time), rel=DISCRETIZATION_TOLERANCE
    )
