"""A tank running an energy balance cools as it drains.

An isothermal tank holds its saturation pressure flat for as long as any
liquid remains, which a self-pressurizing tank does not do: the fluid left
behind boils to refill the ullage and cools doing it. The energy balance
carries the tank's internal energy alongside its mass and takes out the
enthalpy of whatever leaves.
"""

import CoolProp.CoolProp as CP
import pytest

import machwave.models.feed_systems.tank as tank_models

FLUID = "N2O"
VOLUME = 0.01
TEMPERATURE = 293.0
FLUID_MASS = 5.0


def build(isothermal, **overrides):
    arguments = dict(
        fluid_name=FLUID,
        volume=VOLUME,
        temperature=TEMPERATURE,
        initial_fluid_mass=FLUID_MASS,
        isothermal=isothermal,
    )
    arguments.update(overrides)
    return tank_models.Tank(**arguments)


def drain(tank, mass_drained, fluid_mass=FLUID_MASS, internal_energy=None):
    """Take one lump of fluid out, with the enthalpy it carries."""
    if internal_energy is None:
        internal_energy = tank.initial_internal_energy
    outflow_enthalpy = tank.get_outflow_specific_enthalpy(
        fluid_mass, internal_energy, mass_drained=mass_drained
    )
    return (
        fluid_mass - mass_drained,
        internal_energy - mass_drained * outflow_enthalpy,
    )


class TestInitialInternalEnergy:
    def test_matches_the_loaded_state(self):
        tank = build(isothermal=False)

        assert tank.initial_internal_energy == pytest.approx(
            FLUID_MASS
            * CP.PropsSI("U", "T", TEMPERATURE, "D", FLUID_MASS / VOLUME, FLUID)
        )

    def test_an_empty_tank_carries_none(self):
        tank = build(isothermal=False, initial_fluid_mass=0.0)

        assert tank.initial_internal_energy == 0.0


class TestIsothermalTankIgnoresIt:
    def test_temperature_holds(self):
        tank = build(isothermal=True)

        assert tank.get_temperature(FLUID_MASS) == TEMPERATURE
        assert tank.get_temperature(FLUID_MASS, 1.0) == TEMPERATURE

    def test_pressure_holds(self):
        tank = build(isothermal=True)

        assert tank.get_pressure(FLUID_MASS, 1.0) == tank.get_pressure(FLUID_MASS)

    def test_it_needs_no_internal_energy(self):
        tank = build(isothermal=True)

        assert tank.get_pressure(FLUID_MASS) == pytest.approx(tank.saturation_pressure)


class TestEnergyBalanceTank:
    def test_the_loaded_state_agrees_with_the_isothermal_one(self):
        energy_balance = build(isothermal=False)
        isothermal = build(isothermal=True)
        internal_energy = energy_balance.initial_internal_energy

        assert energy_balance.get_temperature(
            FLUID_MASS, internal_energy
        ) == pytest.approx(TEMPERATURE)
        assert energy_balance.get_pressure(
            FLUID_MASS, internal_energy
        ) == pytest.approx(isothermal.get_pressure(FLUID_MASS), rel=1e-6)

    def test_draining_cools_the_tank(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        assert tank.get_temperature(fluid_mass, internal_energy) < TEMPERATURE

    def test_the_pressure_follows_the_temperature_down(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        assert tank.get_pressure(fluid_mass, internal_energy) < tank.get_pressure(
            FLUID_MASS, tank.initial_internal_energy
        )

    def test_the_decay_keeps_going(self):
        tank = build(isothermal=False)

        pressures = []
        fluid_mass, internal_energy = FLUID_MASS, tank.initial_internal_energy
        for _ in range(4):
            fluid_mass, internal_energy = drain(tank, 0.5, fluid_mass, internal_energy)
            pressures.append(tank.get_pressure(fluid_mass, internal_energy))

        assert pressures == sorted(pressures, reverse=True)

    def test_the_pressure_stays_on_the_saturation_curve(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        temperature = tank.get_temperature(fluid_mass, internal_energy)
        assert tank.get_pressure(fluid_mass, internal_energy) == pytest.approx(
            CP.PropsSI("P", "T", temperature, "Q", 0, FLUID), rel=1e-6
        )

    def test_the_density_follows_the_temperature(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        # A colder liquid is a denser one.
        assert tank.get_density(fluid_mass, internal_energy) > tank.get_density(
            FLUID_MASS, tank.initial_internal_energy
        )

    def test_it_asks_for_the_internal_energy(self):
        tank = build(isothermal=False)

        with pytest.raises(ValueError, match="initial_internal_energy"):
            tank.get_pressure(FLUID_MASS)

    def test_a_state_off_the_chart_says_so(self):
        tank = build(isothermal=False)

        with pytest.raises(ValueError, match="outside the range CoolProp"):
            tank.get_pressure(FLUID_MASS, -1e12)

    def test_a_mid_burn_state_the_flash_gets_wrong_stays_on_the_dome(self):
        # CoolProp 6.8 flashes this two-phase state to a single-phase 270.37 K
        density = 454.50072100174214
        specific_internal_energy = 228590.2487156092
        reference_temperature = 291.03099264302705
        reference_quality = 0.17165274259158367
        assert CP.PropsSI(
            "D", "T", reference_temperature, "Q", reference_quality, FLUID
        ) == pytest.approx(density, rel=1e-12)
        tank = build(isothermal=False)
        fluid_mass = density * VOLUME
        internal_energy = specific_internal_energy * fluid_mass

        # 1e-6 K leaves room for round-off in the reference state
        assert tank.get_temperature(fluid_mass, internal_energy) == pytest.approx(
            reference_temperature, abs=1e-6
        )
        # a 1e-6 K error moves the saturation pressure by about 1e-8 relative
        assert tank.get_pressure(fluid_mass, internal_energy) == pytest.approx(
            CP.PropsSI("P", "T", reference_temperature, "Q", 0, FLUID), rel=1e-7
        )
        assert tank.is_delivering_liquid(fluid_mass, internal_energy)


class TestSaturatedMixtureTemperature:
    @pytest.mark.parametrize("temperature", [250.0, 280.0, 300.0])
    @pytest.mark.parametrize("quality", [0.01, 0.5, 0.99, 0.9999])
    def test_matches_coolprop_inside_the_dome(self, temperature, quality):
        tank = build(isothermal=False)

        assert tank.get_saturated_mixture_temperature(
            CP.PropsSI("D", "T", temperature, "Q", quality, FLUID),
            CP.PropsSI("U", "T", temperature, "Q", quality, FLUID),
        ) == pytest.approx(temperature, rel=1e-12)

    def test_resolves_a_state_on_the_dew_line(self):
        tank = tank_models.Tank(
            fluid_name="ETHANOL",
            volume=2.0e-3,
            temperature=300.0,
            initial_fluid_mass=1.55,
            isothermal=False,
        )
        density = 0.08418607188366435
        specific_internal_energy = 712746.8689035089
        fluid_mass = density * tank.volume

        temperature = tank.get_temperature(
            fluid_mass, specific_internal_energy * fluid_mass
        )

        liquid_volume = 1.0 / CP.PropsSI("D", "T", temperature, "Q", 0, "ETHANOL")
        vapor_volume = 1.0 / CP.PropsSI("D", "T", temperature, "Q", 1, "ETHANOL")
        quality = (1.0 / density - liquid_volume) / (vapor_volume - liquid_volume)
        assert 0.999 < quality < 1.0
        # some CoolProp builds resolve this state with their own flash, which
        # holds the internal energy to 2.7e-10 at neighbouring states
        assert CP.PropsSI(
            "U", "T", temperature, "Q", quality, "ETHANOL"
        ) == pytest.approx(specific_internal_energy, rel=1e-9)
        assert tank.get_pressure(
            fluid_mass, specific_internal_energy * fluid_mass
        ) == pytest.approx(CP.PropsSI("P", "T", temperature, "Q", 1, "ETHANOL"))

    @pytest.mark.parametrize(
        "temperature, pressure",
        [(250.0, 1e7), (290.0, 8e6), (350.0, 2e6)],
        ids=["compressed liquid", "dense fluid", "superheated vapor"],
    )
    def test_a_single_phase_state_raises(self, temperature, pressure):
        tank = build(isothermal=False)

        with pytest.raises(ValueError, match="No saturated mixture"):
            tank.get_saturated_mixture_temperature(
                CP.PropsSI("D", "T", temperature, "P", pressure, FLUID),
                CP.PropsSI("U", "T", temperature, "P", pressure, FLUID),
            )


class TestOutflowEnthalpy:
    def test_liquid_leaves_at_the_saturated_liquid_enthalpy(self):
        tank = build(isothermal=False)
        internal_energy = tank.initial_internal_energy

        temperature = tank.get_temperature(FLUID_MASS, internal_energy)
        assert tank.get_outflow_specific_enthalpy(
            FLUID_MASS, internal_energy, mass_drained=1.0
        ) == pytest.approx(CP.PropsSI("H", "T", temperature, "Q", 0, FLUID))

    def test_a_draw_past_the_liquid_takes_saturated_vapor_for_the_rest(self):
        tank = build(isothermal=True)
        liquid_mass = 1e-3
        fluid_mass = tank.saturated_vapor_density * VOLUME + liquid_mass * (
            1.0 - tank.saturated_vapor_density / tank.saturated_liquid_density
        )

        outflow_enthalpy = tank.get_outflow_specific_enthalpy(
            fluid_mass, mass_drained=4 * liquid_mass
        )

        assert outflow_enthalpy == pytest.approx(
            0.25 * CP.PropsSI("H", "T", TEMPERATURE, "Q", 0, FLUID)
            + 0.75 * CP.PropsSI("H", "T", TEMPERATURE, "Q", 1, FLUID)
        )

    def test_a_tank_back_in_the_dome_with_a_trace_of_liquid_keeps_cooling(self):
        tank = build(isothermal=False)
        temperature = 260.0
        vapor_density = CP.PropsSI("D", "T", temperature, "Q", 1, FLUID)
        fluid_mass = 1.0001 * vapor_density * VOLUME
        internal_energy = fluid_mass * CP.PropsSI(
            "U", "T", temperature, "D", fluid_mass / VOLUME, FLUID
        )

        drained_mass, drained_energy = drain(
            tank, 0.5 * fluid_mass, fluid_mass, internal_energy
        )

        assert drained_energy / drained_mass < internal_energy / fluid_mass

    def test_vapor_leaves_at_the_bulk_state(self):
        tank = build(isothermal=True)
        # Below the saturated vapor fill, so no liquid is left to draw on.
        vapor_mass = 0.5 * tank.saturated_vapor_density * VOLUME

        assert tank.get_outflow_specific_enthalpy(
            vapor_mass, mass_drained=0.1 * vapor_mass
        ) == pytest.approx(
            CP.PropsSI("H", "T", TEMPERATURE, "D", vapor_mass / VOLUME, FLUID)
        )

    def test_an_empty_tank_carries_nothing_out(self):
        tank = build(isothermal=False)

        assert tank.get_outflow_specific_enthalpy(0.0, 0.0, mass_drained=0.0) == 0.0
