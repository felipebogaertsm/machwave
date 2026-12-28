"""
Generic hybrid motor burning nitrous oxide with hydroxyl-terminated polybutadiene.

The grain has one circular port, and nitrogen holds the oxidizer tank at a constant
pressure. Doran et al. (2007), AIAA 2007-5352, is the source of the regression rate
coefficients, as listed in Table 3 of Paravan et al. (2023), Aerospace 10(7), 572.
They were fitted to oxidizer mass fluxes from 50 to 230 kg/(s-m^2). This motor runs
above that range for its first 4.8 s, so the simulation warns about the mass flux.
"""

import plotly.graph_objects as go

import machwave.models.feed_systems as feed_systems
import machwave.models.feed_systems.pressurant as pressurant
import machwave.models.feed_systems.regulated_tank as regulated_tank
import machwave.models.grain as grain_models
import machwave.models.motors as motors_models
import machwave.models.propellants.formulations as formulations
import machwave.models.thrust_chamber as thrust_chamber_models
import machwave.services.plots.internal_ballistics as internal_ballistics_plots
import machwave.simulation as simulation_module

THROAT_DIAMETER = 0.024  # [m]
EXIT_DIAMETER = 0.050  # [m]


def main():
    propellant = formulations.hybrid.N2O_HTPB

    segment = grain_models.geometries.MultiPortGrainSegment(
        length=0.45,
        outer_diameter=0.1,
        port_diameter=0.04,
        port_radial_count=1,
        port_level_count=1,
        inhibited_surfaces=grain_models.InhibitedSurfaces(
            upper_end=True, lower_end=True
        ),
    )
    grain = grain_models.Grain(segments=[segment])

    oxidizer_tank = regulated_tank.RegulatedTank(
        "N2O",
        volume=0.0135,
        # at this temperature the vapor pressure is below the tank pressure
        temperature=propellant.fluid_component.initial_temperature,
        initial_fluid_mass=10.0,
        regulator=regulated_tank.PressureRegulator(
            setpoint_pressure=5e6,
            supply=pressurant.PressurantTank(
                pressurant_name="Nitrogen",
                volume=7e-3,
                initial_pressure=30e6,
                initial_temperature=293.15,
            ),
        ),
    )
    feed_system = feed_systems.SingleLinePressureFedFeedSystem.from_oxidizer_tank(
        oxidizer_tank=oxidizer_tank
    )

    thrust_chamber = thrust_chamber_models.HybridMotorThrustChamber(
        nozzle=thrust_chamber_models.Nozzle(
            throat_diameter=THROAT_DIAMETER,
            divergent_angle=15,
            expansion_ratio=(EXIT_DIAMETER / THROAT_DIAMETER) ** 2,
        ),
        injector=thrust_chamber_models.Injector(
            elements={
                "oxidizer": thrust_chamber_models.InjectorElement(
                    discharge_coefficient=0.6,
                    # sized for an average oxidizer mass flow of 0.5 kg/s
                    area=1.6e-5,
                )
            }
        ),
        combustion_chamber=thrust_chamber_models.CombustionChamber(
            inner_diameter=0.102,
            internal_length=0.5,
        ),
        nozzle_exit_to_grain_port_distance=0.1,
    )

    motor = motors_models.HybridMotor(
        grain=grain,
        propellant=propellant,
        thrust_chamber=thrust_chamber,
        feed_system=feed_system,
    )

    simulation = simulation_module.InternalBallisticsSimulation(
        motor=motor,
        params=simulation_module.InternalBallisticsSimulationParams(
            d_t=0.01, igniter_pressure=1e6, external_pressure=1e5
        ),
    )
    result = simulation.run()

    result.report()
    internal_ballistics_plots.thrust_pressure_plot(
        result.time, result.thrust, result.chamber_pressure
    ).show()
    go.Figure(
        data=go.Scatter(x=result.time, y=result.oxidizer_to_fuel_ratio, mode="lines"),
        layout={
            "title": {"text": "<b>Mixture Ratio vs Time</b>"},
            "xaxis": {"title": {"text": "Time (s)"}},
            "yaxis": {"title": {"text": "Oxidizer to Fuel Ratio"}},
        },
    ).show()


if __name__ == "__main__":
    main()
