import pytest

import machwave.models.propellants.properties as propellant_properties
import machwave.models.thrust_chamber as thrust_chamber
import machwave.simulation.biliquid.states as biliquid_states
import machwave.simulation.solid.states as solid_states
import machwave.simulation.states as simulation_states


@pytest.fixture
def nozzle() -> thrust_chamber.Nozzle:
    return thrust_chamber.Nozzle(
        throat_diameter=0.02,
        divergent_angle=15.0,
        expansion_ratio=8.0,
    )


@pytest.fixture
def properties() -> propellant_properties.ThermochemicalProperties:
    return propellant_properties.ThermochemicalProperties(
        k_chamber=1.2,
        k_exhaust=1.2,
        adiabatic_flame_temperature=3000.0,
        molecular_weight_chamber=0.025,
        molecular_weight_exhaust=0.025,
        i_sp_frozen=240.0,
        i_sp_shifting=250.0,
        qsi_chamber=0.3,
        qsi_exhaust=0.3,
    )


@pytest.fixture
def timestep_conditions(nozzle, properties) -> solid_states.SolidTimestepConditions:
    return solid_states.SolidTimestepConditions(
        time=1.0,
        chamber_pressure=7e6,
        external_pressure=1e5,
        exit_pressure=1.2e5,
        effective_expansion_ratio=8.0,
        free_chamber_volume=1e-3,
        propellant_mass=2.0,
        propellant_mass_flow_rate=1.5,
        nozzle=nozzle,
        propellant_properties=properties,
        burn_area=0.05,
        burn_rate=0.006,
        propellant_volume=8e-4,
        web_distance=0.01,
        free_chamber_volume_rate=3e-4,
    )


@pytest.fixture
def biliquid_timestep_conditions(
    nozzle, properties
) -> biliquid_states.BiliquidTimestepConditions:
    return biliquid_states.BiliquidTimestepConditions(
        time=1.0,
        chamber_pressure=2e6,
        external_pressure=1e5,
        exit_pressure=1e5,
        effective_expansion_ratio=8.0,
        free_chamber_volume=1e-3,
        propellant_mass=5.0,
        propellant_mass_flow_rate=2.0,
        nozzle=nozzle,
        propellant_properties=properties,
        fluid_mass_per_line={"oxidizer": 3.0, "fuel": 2.0},
        mass_flow_rate_per_line={"oxidizer": 1.2, "fuel": 0.8},
        oxidizer_to_fuel_ratio=1.5,
        tank_pressure_per_line={"oxidizer": 3e6, "fuel": 3e6},
        tank_temperature_per_line={"oxidizer": 90.0, "fuel": 293.0},
    )


@pytest.fixture
def base_timestep_conditions(
    nozzle, properties
) -> simulation_states.TimestepConditions:
    """Hold only the fields every motor type shares."""
    return simulation_states.TimestepConditions(
        time=1.0,
        chamber_pressure=2e6,
        external_pressure=1e5,
        exit_pressure=1e5,
        effective_expansion_ratio=8.0,
        free_chamber_volume=1e-3,
        propellant_mass=5.0,
        propellant_mass_flow_rate=2.0,
        nozzle=nozzle,
        propellant_properties=properties,
    )
