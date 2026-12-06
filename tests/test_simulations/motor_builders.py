"""
Shared motor + simulation-params builders for end-to-end simulation tests,
adapter tests and benchmarks.

These configurations mirror the example scripts under examples/ (apcp_motor,
kappa_rnakka, nero_motor, 1kn_biliquid_engine) and the RocketPy adapter docs
example, but are duplicated here so tests stay independent of the example layer.
"""

from __future__ import annotations

import math

import machwave.models.feed_systems as feed_systems_models
import machwave.models.grain as grain_models
import machwave.models.motors as motors_models
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
import machwave.models.propellants.formulations.solid as solid_propellants
import machwave.models.thrust_chamber as thrust_chamber_models
import machwave.simulation as machwave_simulation
from tests.factories import (
    BatesSegmentFactory,
    BiliquidEngineFactory,
    BiliquidEngineThrustChamberFactory,
    BiliquidPropellantFactory,
    CombustionChamberFactory,
    FinocylGrainSegmentFactory,
    FuelComponentFactory,
    InjectorElementFactory,
    InjectorFactory,
    NozzleFactory,
    OxidizerComponentFactory,
    SolidMotorFactory,
    SolidMotorThrustChamberFactory,
    StackedTankPressureFedFeedSystemFactory,
    TankFactory,
    TankPlacementFactory,
)


def build_apcp_motor() -> tuple[
    motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
]:
    """MIT Cherry Limeade APCP motor with five identical BATES segments."""
    grain = grain_models.Grain(spacing=0.01)
    bates_segment = BatesSegmentFactory.build(
        outer_diameter=0.085, core_diameter=0.035, length=0.150
    )
    for _ in range(5):
        grain.add_segment(bates_segment)

    thrust_chamber = SolidMotorThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=0.022,
            divergent_angle=12,
            expansion_ratio=8,
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=89.25e-3,
            internal_length=grain.total_length + 0.01,
        ),
        dry_mass=6.0,
        center_of_gravity_coordinate=(0.35, 0.0, 0.0),
    )
    motor = SolidMotorFactory.build(
        grain=grain,
        propellant=solid_propellants.MIT_CHERRY_LIMEADE,
        thrust_chamber=thrust_chamber,
        nozzle_loss_model=nozzle_losses.presets.spp1975_solid_loss_model(
            other_losses=0.12
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.01,
        igniter_pressure=1e6,
        external_pressure=1e5,
    )
    return motor, params


def build_kappa_rnakka_motor() -> tuple[
    motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
]:
    """Richard Nakka's Kappa motor (KNDX, four BATES segments)."""
    grain = grain_models.Grain(spacing=5e-3)
    bates_segment = BatesSegmentFactory.build(
        outer_diameter=55e-3, core_diameter=19e-3, length=101.6e-3
    )
    for _ in range(4):
        grain.add_segment(bates_segment)

    thrust_chamber = SolidMotorThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=12.8e-3,
            divergent_angle=12,
            expansion_ratio=11,
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=58e-3,
            internal_length=grain.total_length + 5e-3,
        ),
        center_of_gravity_coordinate=(0.035, 0.0, 0.0),
    )
    motor = SolidMotorFactory.build(
        grain=grain,
        propellant=solid_propellants.KNDX,
        thrust_chamber=thrust_chamber,
        nozzle_loss_model=nozzle_losses.presets.spp1975_solid_loss_model(
            other_losses=0.12
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.001,
        igniter_pressure=1e6,
        external_pressure=1e5,
    )
    return motor, params


def build_nero_motor() -> tuple[
    motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
]:
    """Supernova Rocketry Nero motor (KNDX, four BATES segments)."""
    grain = grain_models.Grain(spacing=10e-3)
    bates_segment = BatesSegmentFactory.build(
        outer_diameter=41e-3, core_diameter=15e-3, length=67.5e-3
    )
    for _ in range(4):
        grain.add_segment(bates_segment)

    thrust_chamber = SolidMotorThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=9.5e-3,
            divergent_angle=12,
            expansion_ratio=8,
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=42.5e-3,
            internal_length=grain.total_length + 10e-3,
        ),
        center_of_gravity_coordinate=(0.04, 0.0, 0.0),
    )
    motor = SolidMotorFactory.build(
        grain=grain,
        propellant=solid_propellants.KNDX,
        thrust_chamber=thrust_chamber,
        nozzle_loss_model=nozzle_losses.presets.spp1975_solid_loss_model(
            other_losses=0.12
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.01,
        igniter_pressure=1e6,
        external_pressure=1e5,
    )
    return motor, params


def build_finocyl_motor() -> tuple[
    motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
]:
    """Small single-segment finocyl (3D fast marching method) motor.

    Short grain so the fast marching method grid and per-step cost stay small,
    for exercising the 3D solid path (including tail-off past burnout).
    """
    grain = grain_models.Grain()
    grain.add_segment(
        FinocylGrainSegmentFactory.build(
            length=0.05,
            outer_diameter=0.05,
            core_diameter=0.02,
            number_of_fins=4,
            fin_length=0.008,
            fin_width=0.003,
        )
    )

    thrust_chamber = SolidMotorThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=0.012,
            divergent_angle=12,
            expansion_ratio=8,
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=0.048,
            internal_length=grain.total_length + 0.01,
        ),
    )
    motor = SolidMotorFactory.build(
        grain=grain,
        propellant=solid_propellants.KNDX,
        thrust_chamber=thrust_chamber,
        nozzle_loss_model=nozzle_losses.presets.spp1975_solid_loss_model(
            other_losses=0.12
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.005,
        igniter_pressure=1e6,
        external_pressure=1e5,
    )
    return motor, params


def build_rocketpy_example_motor(
    *,
    segments: list[grain_models.GrainSegment] | None = None,
    dry_center_of_gravity: float = 0.35,
) -> tuple[
    motors_models.SolidMotor, machwave_simulation.InternalBallisticsSimulationParams
]:
    """KNSB motor of the RocketPy adapter example, four BATES segments by default.

    Args:
        segments: Grain segments replacing the four identical BATES segments.
        dry_center_of_gravity: Axial dry center of gravity from the nozzle exit [m].
    """
    if segments is None:
        segments = [
            BatesSegmentFactory.build(
                outer_diameter=0.085, core_diameter=0.035, length=0.150
            )
        ] * 4
    grain = grain_models.Grain(spacing=0.01)
    for segment in segments:
        grain.add_segment(segment)

    thrust_chamber = SolidMotorThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=0.022,
            divergent_angle=12,
            expansion_ratio=8,
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=89.25e-3,
            internal_length=grain.total_length + 0.01,
        ),
        dry_mass=6.0,
        center_of_gravity_coordinate=(dry_center_of_gravity, 0.0, 0.0),
        moment_of_inertia=(0.19, 0.19, 0.008),
    )
    motor = SolidMotorFactory.build(
        grain=grain,
        propellant=solid_propellants.KNSB_NAKKA,
        thrust_chamber=thrust_chamber,
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=0.01,
        igniter_pressure=1e6,
        external_pressure=1.013e5,
    )
    return motor, params


def build_1kn_biliquid_engine(
    *, dyer_oxidizer: bool = False, oxidizer_mass: float = 2.78
) -> tuple[
    motors_models.BiliquidEngine, machwave_simulation.InternalBallisticsSimulationParams
]:
    """
    1 kN-class N2O / Ethanol biliquid engine (HalfCat Sphinx-like).

    Both tanks are isothermal. The energy balance makes a full burn about four times
    slower.

    Args:
        dyer_oxidizer: Whether the oxidizer element blends in the equilibrium
            flow, as in the example. Each blended flow costs a CoolProp sweep, so
            the default runs the element in its incompressible limit.
        oxidizer_mass: Nitrous oxide loaded in the oxidizer tank [kg].
    """
    if dyer_oxidizer:
        oxidizer_element = InjectorElementFactory.build(
            # sized for an oxidizer-to-fuel ratio of 1.95 at 0.1 s
            area=2.097e-5 / 0.48,
        )
        # flows at 1 s
        oxidizer_line_flow, fuel_line_flow = 0.7976, 0.3849
    else:
        oxidizer_element = InjectorElementFactory.build(
            area=1.4e-5 / 0.48, non_equilibrium_factor=math.inf
        )
        oxidizer_line_flow, fuel_line_flow = 0.8406, 0.5015

    oxidizer = OxidizerComponentFactory.build(initial_temperature=300.0)
    fuel = FuelComponentFactory.build()
    propellant = BiliquidPropellantFactory.build(
        components=[oxidizer, fuel],
        oxidizer_to_fuel_ratio=1.9495,
    )

    feed_system = StackedTankPressureFedFeedSystemFactory.build(
        oxidizer_tank=TankFactory.build(
            fluid_name="N2O",
            volume=3.80e-3,
            temperature=oxidizer.initial_temperature,
            initial_fluid_mass=oxidizer_mass,
            isothermal=True,
        ),
        fuel_tank=TankFactory.build(
            fluid_name="ETHANOL",
            volume=2.0e-3,
            temperature=fuel.initial_temperature,
            initial_fluid_mass=1.55,
            isothermal=True,
        ),
        piston_loss=1e5,
        oxidizer_line_resistance=(
            feed_systems_models.QuadraticLoss.from_design_point(
                pressure_drop=2e5,
                mass_flow=oxidizer_line_flow,
                density=724.7,
                flow_area=9.37e-5,
            )
        ),
        fuel_line_resistance=feed_systems_models.QuadraticLoss.from_design_point(
            pressure_drop=2e5,
            mass_flow=fuel_line_flow,
            density=783.45,
            flow_area=9.37e-5,
        ),
        oxidizer_tank_placement=TankPlacementFactory.build(
            inner_diameter=0.1, nozzle_exit_to_aft_end_distance=0.53
        ),
        fuel_tank_placement=TankPlacementFactory.build(
            inner_diameter=0.1, nozzle_exit_to_aft_end_distance=0.25
        ),
    )

    thrust_chamber = BiliquidEngineThrustChamberFactory.build(
        nozzle=NozzleFactory.build(
            throat_diameter=25.4e-3,
            divergent_angle=12,
            expansion_ratio=4,
        ),
        injector=InjectorFactory.build(
            elements={
                "oxidizer": oxidizer_element,
                "fuel": InjectorElementFactory.build(area=8.2e-6 / 0.48),
            }
        ),
        combustion_chamber=CombustionChamberFactory.build(
            inner_diameter=66e-3,
            internal_length=13e-3,
        ),
    )

    motor = BiliquidEngineFactory.build(
        propellant=propellant,
        feed_system=feed_system,
        thrust_chamber=thrust_chamber,
        characteristic_velocity_efficiency=0.98,
        nozzle_loss_model=nozzle_losses.presets.constant_efficiency_loss_model(
            efficiency=0.88, mixture_type=propellants.MixtureType.BILIQUID
        ),
    )
    params = machwave_simulation.InternalBallisticsSimulationParams(
        d_t=1e-4,
        igniter_pressure=1e6,
        external_pressure=1e5,
    )
    return motor, params
