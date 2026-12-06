"""A tank running an energy balance cools as it drains.

An isothermal tank holds its saturation pressure flat for as long as any
liquid remains, which a self-pressurizing tank does not do: the fluid left
behind boils to refill the ullage and cools doing it. The energy balance
carries the tank's internal energy alongside its mass and takes out the
enthalpy of whatever leaves.
"""

import math

import CoolProp.CoolProp as CP
import pytest
import scipy.integrate

import machwave.models.feed_systems.lines as line_models
import machwave.models.feed_systems.tank as tank_models

FLUID = "N2O"
VOLUME = 0.01
TEMPERATURE = 293.0
FLUID_MASS = 5.0


def get_state(tank, fluid_mass, internal_energy=None, *, volume=None):
    return tank.get_state(
        line_models.LineState(fluid_mass=fluid_mass, internal_energy=internal_energy),
        volume=volume,
    )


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
        get_state(tank, fluid_mass, internal_energy), mass_drained=mass_drained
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

        assert get_state(tank, FLUID_MASS).temperature == TEMPERATURE
        assert get_state(tank, FLUID_MASS, 1.0).temperature == TEMPERATURE

    def test_pressure_holds(self):
        tank = build(isothermal=True)

        assert (
            get_state(tank, FLUID_MASS, 1.0).pressure
            == get_state(tank, FLUID_MASS).pressure
        )

    def test_it_needs_no_internal_energy(self):
        tank = build(isothermal=True)

        assert get_state(tank, FLUID_MASS).pressure == pytest.approx(
            tank.saturation_pressure
        )


class TestEnergyBalanceTank:
    def test_the_loaded_state_agrees_with_the_isothermal_one(self):
        energy_balance = build(isothermal=False)
        isothermal = build(isothermal=True)
        internal_energy = energy_balance.initial_internal_energy

        assert get_state(
            energy_balance, FLUID_MASS, internal_energy
        ).temperature == pytest.approx(TEMPERATURE)
        assert get_state(
            energy_balance, FLUID_MASS, internal_energy
        ).pressure == pytest.approx(
            get_state(isothermal, FLUID_MASS).pressure, rel=1e-6
        )

    def test_draining_cools_the_tank(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        assert get_state(tank, fluid_mass, internal_energy).temperature < TEMPERATURE

    def test_the_pressure_follows_the_temperature_down(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        assert (
            get_state(tank, fluid_mass, internal_energy).pressure
            < get_state(tank, FLUID_MASS, tank.initial_internal_energy).pressure
        )

    def test_the_decay_keeps_going(self):
        tank = build(isothermal=False)

        pressures = []
        fluid_mass, internal_energy = FLUID_MASS, tank.initial_internal_energy
        for _ in range(4):
            fluid_mass, internal_energy = drain(tank, 0.5, fluid_mass, internal_energy)
            pressures.append(get_state(tank, fluid_mass, internal_energy).pressure)

        assert pressures == sorted(pressures, reverse=True)

    def test_the_pressure_stays_on_the_saturation_curve(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        temperature = get_state(tank, fluid_mass, internal_energy).temperature
        assert get_state(tank, fluid_mass, internal_energy).pressure == pytest.approx(
            CP.PropsSI("P", "T", temperature, "Q", 0, FLUID), rel=1e-6
        )

    def test_the_density_follows_the_temperature(self):
        tank = build(isothermal=False)

        fluid_mass, internal_energy = drain(tank, 1.0)

        # A colder liquid is a denser one.
        assert (
            get_state(tank, fluid_mass, internal_energy).density
            > get_state(tank, FLUID_MASS, tank.initial_internal_energy).density
        )

    def test_it_asks_for_the_internal_energy(self):
        tank = build(isothermal=False)

        with pytest.raises(ValueError, match="initial_internal_energy"):
            get_state(tank, FLUID_MASS).pressure

    def test_a_state_off_the_chart_says_so(self):
        tank = build(isothermal=False)

        with pytest.raises(ValueError, match="outside the range CoolProp"):
            get_state(tank, FLUID_MASS, -1e12).pressure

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
        assert get_state(
            tank, fluid_mass, internal_energy
        ).temperature == pytest.approx(reference_temperature, abs=1e-6)
        # a 1e-6 K error moves the saturation pressure by about 1e-8 relative
        assert get_state(tank, fluid_mass, internal_energy).pressure == pytest.approx(
            CP.PropsSI("P", "T", reference_temperature, "Q", 0, FLUID), rel=1e-7
        )
        assert get_state(tank, fluid_mass, internal_energy).is_delivering_liquid


class TestOutflowEnthalpy:
    def test_liquid_leaves_at_the_saturated_liquid_enthalpy(self):
        tank = build(isothermal=False)
        internal_energy = tank.initial_internal_energy

        temperature = get_state(tank, FLUID_MASS, internal_energy).temperature
        assert tank.get_outflow_specific_enthalpy(
            get_state(tank, FLUID_MASS, internal_energy), mass_drained=1.0
        ) == pytest.approx(CP.PropsSI("H", "T", temperature, "Q", 0, FLUID))

    def test_a_draw_past_the_liquid_takes_saturated_vapor_for_the_rest(self):
        tank = build(isothermal=True)
        liquid_mass = 1e-3
        fluid_mass = tank.saturated_vapor_density * VOLUME + liquid_mass * (
            1.0 - tank.saturated_vapor_density / tank.saturated_liquid_density
        )

        outflow_enthalpy = tank.get_outflow_specific_enthalpy(
            get_state(tank, fluid_mass), mass_drained=4 * liquid_mass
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
            get_state(tank, vapor_mass), mass_drained=0.1 * vapor_mass
        ) == pytest.approx(
            CP.PropsSI("H", "T", TEMPERATURE, "D", vapor_mass / VOLUME, FLUID)
        )

    def test_an_empty_tank_carries_nothing_out(self):
        tank = build(isothermal=False)

        assert (
            tank.get_outflow_specific_enthalpy(
                get_state(tank, 0.0, 0.0), mass_drained=0.0
            )
            == 0.0
        )


class TestAgainstTheIsentropicDrain:
    """A slow adiabatic drain is isentropic, giving an independent reference."""

    FINAL_FLUID_MASS = 1.6  # above the 1.57 kg of saturated vapor at 293 K
    MASS_STEPS = (2e-2, 1e-2, 5e-3)
    TEMPERATURE_STEP = 1e-3

    @staticmethod
    def get_saturation_properties(temperature):
        return [
            CP.PropsSI(key, "T", temperature, "Q", quality, FLUID)
            for key, quality in (("D", 0), ("D", 1), ("S", 0), ("S", 1))
        ]

    @classmethod
    def get_entropy(cls, temperature, fluid_mass):
        liquid_density, vapor_density, liquid_entropy, vapor_entropy = (
            cls.get_saturation_properties(temperature)
        )
        latent_entropy_per_volume = (vapor_entropy - liquid_entropy) / (
            1.0 / vapor_density - 1.0 / liquid_density
        )
        return (
            fluid_mass * liquid_entropy
            + (VOLUME - fluid_mass / liquid_density) * latent_entropy_per_volume
        )

    @classmethod
    def get_isentropic_temperature(cls):
        def get_temperature_slope(fluid_mass, state):
            temperature = state[0]
            liquid_density, vapor_density, liquid_entropy, vapor_entropy = (
                cls.get_saturation_properties(temperature)
            )
            entropy_slope = (
                cls.get_entropy(temperature + cls.TEMPERATURE_STEP, fluid_mass)
                - cls.get_entropy(temperature - cls.TEMPERATURE_STEP, fluid_mass)
            ) / (2 * cls.TEMPERATURE_STEP)
            # the outflow leaves at the liquid entropy
            return [
                (vapor_entropy - liquid_entropy)
                / liquid_density
                / (1.0 / vapor_density - 1.0 / liquid_density)
                / entropy_slope
            ]

        solution = scipy.integrate.solve_ivp(
            get_temperature_slope,
            (FLUID_MASS, cls.FINAL_FLUID_MASS),
            [TEMPERATURE],
            rtol=1e-10,
            atol=1e-8,
        )
        return solution.y[0, -1]

    @classmethod
    def drain_to_the_final_mass(cls, mass_step):
        tank = build(isothermal=False)
        fluid_mass, internal_energy = FLUID_MASS, tank.initial_internal_energy
        steps = round((FLUID_MASS - cls.FINAL_FLUID_MASS) / mass_step)
        for _ in range(steps):
            fluid_mass, internal_energy = drain(
                tank, mass_step, fluid_mass, internal_energy
            )
        return tank, fluid_mass, internal_energy

    def test_the_drain_follows_the_isentrope(self):
        tank, fluid_mass, internal_energy = self.drain_to_the_final_mass(
            self.MASS_STEPS[-1]
        )

        reference_temperature = self.get_isentropic_temperature()

        # about 12 K of decay. Measured within 0.01 K and 2e-4 of the pressure
        assert reference_temperature < TEMPERATURE - 12.0
        assert get_state(
            tank, fluid_mass, internal_energy
        ).temperature == pytest.approx(reference_temperature, abs=0.05)
        assert get_state(tank, fluid_mass, internal_energy).pressure == pytest.approx(
            CP.PropsSI("P", "T", reference_temperature, "Q", 0, FLUID), rel=5e-4
        )

    def test_the_explicit_drain_is_first_order(self):
        reference_temperature = self.get_isentropic_temperature()
        errors = []
        for mass_step in self.MASS_STEPS:
            tank, fluid_mass, internal_energy = self.drain_to_the_final_mass(mass_step)
            errors.append(
                get_state(tank, fluid_mass, internal_energy).temperature
                - reference_temperature
            )

        observed_orders = [
            math.log2(coarse / fine) for coarse, fine in zip(errors, errors[1:])
        ]

        # measured 1.0016 and 1.0008
        assert observed_orders == pytest.approx([1.0, 1.0], abs=0.05)
