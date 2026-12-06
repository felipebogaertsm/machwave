"""
Sample 1kN biliquid rocket engine, similar to HalfCat's Sphinx.
"""

import machwave.common.mass_properties as mass_properties
import machwave.models.feed_systems as feed_systems
import machwave.models.feed_systems.tank as tank
import machwave.models.motors as motors_models
import machwave.models.nozzle_losses as nozzle_losses
import machwave.models.propellants as propellants
import machwave.models.thrust_chamber as thrust_chamber_models
import machwave.services.plots.internal_ballistics as internal_ballistics_plots
import machwave.simulation as simulation_module

FUEL_NAME = "Ethanol"
OXIDIZER_NAME = "N2O"
OXIDIZER_TANK_TEMPERATURE = 300.0  # [K]
# CEA thermo library value for gaseous nitrous oxide
OXIDIZER_GAS_HEAT_OF_FORMATION = 81600.0  # [J/mol]
FUEL_TANK_TEMPERATURE = 298.15  # [K]
# liquid ethanol at 298.15 K, as in RocketCEA's built-in "Ethanol" card
FUEL_ENTHALPY = -277692.1  # [J/mol]


def main():
    oxidizer = propellants.PropellantComponent.from_saturated_liquid(
        name="N2O(L)",
        role=propellants.ComponentRole.OXIDIZER,
        chemical_formula={"N": 2, "O": 1},
        fluid_name="NitrousOxide",
        gas_heat_of_formation=OXIDIZER_GAS_HEAT_OF_FORMATION,
        initial_temperature=OXIDIZER_TANK_TEMPERATURE,
    )
    fuel = propellants.PropellantComponent(
        name=FUEL_NAME,
        role=propellants.ComponentRole.FUEL,
        density=789.0,
        chemical_formula={"C": 2, "H": 6, "O": 1},
        enthalpy=FUEL_ENTHALPY,
        initial_temperature=FUEL_TANK_TEMPERATURE,
    )

    propellant = propellants.BiliquidPropellant(
        name=f"{OXIDIZER_NAME}/{FUEL_NAME}",
        components=[oxidizer, fuel],
        oxidizer_to_fuel_ratio=1.9495,
    )

    fuel_tank = tank.Tank(
        FUEL_NAME.upper(),
        volume=2.0e-3,
        temperature=FUEL_TANK_TEMPERATURE,
        initial_fluid_mass=1.55,
        isothermal=True,
    )
    oxidizer_tank = tank.Tank(
        OXIDIZER_NAME,
        volume=3.80e-3,
        temperature=OXIDIZER_TANK_TEMPERATURE,
        initial_fluid_mass=2.78,
    )

    feed_system = feed_systems.StackedTankPressureFedFeedSystem.from_oxidizer_and_fuel(
        oxidizer_tank=oxidizer_tank,
        fuel_tank=fuel_tank,
        piston_loss=1e5,
        oxidizer_line_resistance=feed_systems.QuadraticLoss.from_design_point(
            pressure_drop=2e5, mass_flow=0.7976, density=724.7, flow_area=9.37e-5
        ),
        fuel_line_resistance=feed_systems.QuadraticLoss.from_design_point(
            pressure_drop=2e5, mass_flow=0.3849, density=783.45, flow_area=9.37e-5
        ),
        stack_placement=feed_systems.TankPlacement(
            inner_diameter=0.1, nozzle_exit_to_aft_end_distance=0.25
        ),
    )

    nozzle = thrust_chamber_models.Nozzle(
        throat_diameter=25.4e-3,
        divergent_angle=12,
        expansion_ratio=4,
    )

    injector = thrust_chamber_models.Injector(
        elements={
            "oxidizer": thrust_chamber_models.InjectorElement(
                discharge_coefficient=0.48,
                # sized for an oxidizer-to-fuel ratio of 1.95 at 0.1 s
                area=2.097e-5 / 0.48,
            ),
            "fuel": thrust_chamber_models.InjectorElement(
                discharge_coefficient=0.48, area=8.2e-6 / 0.48
            ),
        }
    )

    chamber = thrust_chamber_models.CombustionChamber(
        inner_diameter=66e-3,
        internal_length=13e-3,
    )
    thrust_chamber = thrust_chamber_models.BiliquidEngineThrustChamber(
        nozzle=nozzle,
        injector=injector,
        combustion_chamber=chamber,
        # estimates for a tank stack about 1 m long
        dry_mass_properties=mass_properties.DryMassProperties(
            dry_mass=6.0,
            center_of_gravity_coordinate=(0.5, 0.0, 0.0),
            moment_of_inertia=(0.5, 0.5, 0.008),
        ),
    )

    engine = motors_models.BiliquidEngine(
        propellant=propellant,
        feed_system=feed_system,
        thrust_chamber=thrust_chamber,
        characteristic_velocity_efficiency=0.98,
        nozzle_loss_model=nozzle_losses.presets.constant_efficiency_loss_model(
            efficiency=0.88, mixture_type=propellants.MixtureType.BILIQUID
        ),
    )

    sim_params = simulation_module.InternalBallisticsSimulationParams(
        d_t=1e-4, igniter_pressure=1e6, external_pressure=1e5
    )
    simulation = simulation_module.InternalBallisticsSimulation(
        motor=engine, params=sim_params
    )

    result = simulation.run()

    result.report()
    internal_ballistics_plots.thrust_pressure_plot(
        result.time, result.thrust, result.chamber_pressure
    ).show()
    internal_ballistics_plots.plot_tank_profiles(
        result.time,
        result.tank_pressure_per_line,
        result.fluid_mass_per_line,
    ).show()


if __name__ == "__main__":
    main()
