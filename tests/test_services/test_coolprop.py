"""Tests for CoolPropService."""

import copy
import pickle

import CoolProp.CoolProp as CP
import pytest

import machwave.services.coolprop as coolprop_service

FLUID_NAME = "N2O"
TEMPERATURE = 293.0
# NIST Chemistry WebBook, nitrous oxide
NIST_MOLAR_MASS = 0.0440128  # [kg/mol]


@pytest.fixture
def service() -> coolprop_service.CoolPropService:
    return coolprop_service.CoolPropService(FLUID_NAME)


def test_get_triple_point_temperature(service):
    assert service.get_triple_point_temperature() == CP.PropsSI("Ttriple", FLUID_NAME)


def test_get_critical_temperature(service):
    assert service.get_critical_temperature() == CP.PropsSI("Tcrit", FLUID_NAME)


def test_get_critical_pressure(service):
    assert service.get_critical_pressure() == CP.PropsSI("Pcrit", FLUID_NAME)


def test_get_saturation_temperature(service):
    pressure = CP.PropsSI("P", "T", TEMPERATURE, "Q", 0, FLUID_NAME)

    assert service.get_saturation_temperature(pressure) == pytest.approx(
        TEMPERATURE, rel=1e-9
    )


# CoolProp's own lookup does not converge just below the critical pressure
@pytest.mark.parametrize("pressure_ratio", [0.99, 0.995, 0.999, 0.9999])
def test_get_saturation_temperature_near_the_critical_point(pressure_ratio):
    ethanol = coolprop_service.CoolPropService("Ethanol")
    pressure = pressure_ratio * ethanol.get_critical_pressure()

    # where the CoolProp lookup converges here, it is off by up to 0.02 % in pressure
    assert ethanol.get_saturation_pressure(
        ethanol.get_saturation_temperature(pressure)
    ) == pytest.approx(pressure, rel=5e-4)


@pytest.mark.parametrize(
    ("temperature_ratio", "pressure_ratio", "is_boiling"),
    [
        (0.9, 0.9, False),
        (0.9, 0.1, True),
        (1.1, 0.9, True),
        (0.9, 1.1, False),
        (1.1, 1.1, False),
    ],
)
def test_only_a_subcritical_pressure_can_boil(
    service, temperature_ratio, pressure_ratio, is_boiling
):
    assert (
        service.is_boiling(
            temperature=temperature_ratio * service.get_critical_temperature(),
            pressure=pressure_ratio * service.get_critical_pressure(),
        )
        is is_boiling
    )


def test_a_saturated_liquid_is_boiling(service):
    assert service.is_boiling(
        temperature=TEMPERATURE,
        pressure=service.get_saturation_pressure(TEMPERATURE),
    )


def test_get_saturation_pressure(service):
    assert service.get_saturation_pressure(TEMPERATURE) == CP.PropsSI(
        "P", "T", TEMPERATURE, "Q", 0, FLUID_NAME
    )


def test_a_repeated_saturation_lookup_costs_one_coolprop_call(monkeypatch):
    calls = []
    get_property = CP.PropsSI

    def counting_get_property(*args):
        calls.append(args)
        return get_property(*args)

    monkeypatch.setattr(CP, "PropsSI", counting_get_property)
    # no other test looks this temperature up
    temperature = 291.234

    pressures = [
        coolprop_service.CoolPropService(FLUID_NAME).get_saturation_pressure(
            temperature
        )
        for _ in range(3)
    ]

    assert pressures == [get_property("P", "T", temperature, "Q", 0, FLUID_NAME)] * 3
    assert len(calls) == 1


def test_get_saturated_liquid_density(service):
    assert service.get_saturated_liquid_density(TEMPERATURE) == CP.PropsSI(
        "D", "T", TEMPERATURE, "Q", 0, FLUID_NAME
    )


def test_get_saturation_state(service):
    assert service.get_saturation_state(
        TEMPERATURE
    ) == coolprop_service.EquilibriumState(
        temperature=TEMPERATURE,
        pressure=CP.PropsSI("P", "T", TEMPERATURE, "Q", 0, FLUID_NAME),
        saturated_liquid_density=CP.PropsSI("D", "T", TEMPERATURE, "Q", 0, FLUID_NAME),
        saturated_vapor_density=CP.PropsSI("D", "T", TEMPERATURE, "Q", 1, FLUID_NAME),
    )


def test_get_saturated_liquid_enthalpy(service):
    assert service.get_saturated_liquid_enthalpy(TEMPERATURE) == CP.PropsSI(
        "H", "T", TEMPERATURE, "Q", 0, FLUID_NAME
    )


def test_get_saturated_liquid_entropy(service):
    assert service.get_saturated_liquid_entropy(TEMPERATURE) == CP.PropsSI(
        "S", "T", TEMPERATURE, "Q", 0, FLUID_NAME
    )


def test_get_enthalpy_at_temperature_pressure(service):
    pressure = service.get_saturation_pressure(TEMPERATURE) + 5e5
    assert service.get_enthalpy_at_temperature_pressure(
        TEMPERATURE, pressure
    ) == CP.PropsSI("H", "T", TEMPERATURE, "P", pressure, FLUID_NAME)


def test_get_entropy_at_temperature_pressure(service):
    pressure = service.get_saturation_pressure(TEMPERATURE) + 5e5
    assert service.get_entropy_at_temperature_pressure(
        TEMPERATURE, pressure
    ) == CP.PropsSI("S", "T", TEMPERATURE, "P", pressure, FLUID_NAME)


def test_get_density_at_pressure_entropy(service):
    pressure = service.get_saturation_pressure(TEMPERATURE)
    entropy = service.get_saturated_liquid_entropy(TEMPERATURE)
    assert service.get_density_at_pressure_entropy(pressure, entropy) == CP.PropsSI(
        "D", "P", pressure, "S", entropy, FLUID_NAME
    )


def test_get_enthalpy_at_pressure_entropy(service):
    pressure = service.get_saturation_pressure(TEMPERATURE)
    entropy = service.get_saturated_liquid_entropy(TEMPERATURE)
    assert service.get_enthalpy_at_pressure_entropy(pressure, entropy) == CP.PropsSI(
        "H", "P", pressure, "S", entropy, FLUID_NAME
    )


@pytest.mark.parametrize(
    "temperature, density",
    [
        (290.0, 500.0),  # inside the dome
        (300.0, 731.58),  # compressed liquid, a 1% overfill
        (290.0, 50.0),  # superheated vapor
    ],
)
def test_a_flash_coolprop_gets_right_is_kept(service, temperature, density):
    internal_energy = CP.PropsSI("U", "T", temperature, "D", density, FLUID_NAME)

    state = service.get_equilibrium_state(density, internal_energy)

    assert state.temperature == CP.PropsSI(
        "T", "D", density, "U", internal_energy, FLUID_NAME
    )
    assert state.pressure == CP.PropsSI(
        "P", "D", density, "U", internal_energy, FLUID_NAME
    )


def test_a_supercritical_state_raises(service):
    density = 454.0
    internal_energy = CP.PropsSI("U", "T", 320.0, "D", density, FLUID_NAME)

    with pytest.raises(ValueError, match="is supercritical at 320"):
        service.get_equilibrium_state(density, internal_energy)


def test_a_state_off_the_chart_raises(service):
    with pytest.raises(ValueError, match="nor on the saturation dome"):
        service.get_equilibrium_state(500.0, -1e12)


class TestAStateTheFlashGetsWrong:
    """CoolProp 6.8 flashes this nitrous oxide mix to a single-phase 270.37 K."""

    DENSITY = 454.50072100174214
    INTERNAL_ENERGY = 228590.2487156092
    TEMPERATURE = 291.03099264302705
    QUALITY = 0.17165274259158367

    def test_the_reference_is_the_state_asked_for(self):
        assert CP.PropsSI(
            "D", "T", self.TEMPERATURE, "Q", self.QUALITY, FLUID_NAME
        ) == pytest.approx(self.DENSITY, rel=1e-12)
        assert CP.PropsSI(
            "U", "T", self.TEMPERATURE, "Q", self.QUALITY, FLUID_NAME
        ) == pytest.approx(self.INTERNAL_ENERGY, rel=1e-12)

    def test_the_temperature_is_on_the_dome(self, service):
        # 1e-6 K leaves room for round-off in the reference state
        state = service.get_equilibrium_state(self.DENSITY, self.INTERNAL_ENERGY)

        assert state.temperature == pytest.approx(self.TEMPERATURE, abs=1e-6)

    def test_the_pressure_is_the_saturation_pressure(self, service):
        # a 1e-6 K error moves the saturation pressure by about 1e-8 relative
        state = service.get_equilibrium_state(self.DENSITY, self.INTERNAL_ENERGY)

        assert state.pressure == pytest.approx(
            CP.PropsSI("P", "T", self.TEMPERATURE, "Q", 0, FLUID_NAME), rel=1e-7
        )


def test_a_service_that_has_flashed_can_be_copied_and_pickled(service):
    density = 500.0
    internal_energy = CP.PropsSI("U", "T", 290.0, "D", density, FLUID_NAME)
    state = service.get_equilibrium_state(density, internal_energy)

    for copied in (copy.deepcopy(service), pickle.loads(pickle.dumps(service))):
        assert copied.get_equilibrium_state(density, internal_energy) == state


def test_get_molar_mass(service):
    # the reference is written to six significant figures
    assert service.get_molar_mass() == pytest.approx(NIST_MOLAR_MASS, rel=1e-6)


@pytest.mark.parametrize(
    "pressure_ratio",
    [
        1.0,  # saturated liquid
        0.7,  # two-phase
    ],
)
def test_get_density_and_enthalpy_at_pressure_entropy(service, pressure_ratio):
    """One flash returns exactly the values of the two point lookups."""
    pressure = pressure_ratio * service.get_saturation_pressure(TEMPERATURE)
    entropy = service.get_saturated_liquid_entropy(TEMPERATURE)

    assert service.get_density_and_enthalpy_at_pressure_entropy(pressure, entropy) == (
        CP.PropsSI("D", "P", pressure, "S", entropy, FLUID_NAME),
        CP.PropsSI("H", "P", pressure, "S", entropy, FLUID_NAME),
    )


@pytest.mark.parametrize("pressure", [3.0e6, 3.38e6, 5.0e6])
def test_get_temperature_and_density_at_pressure_enthalpy(pressure):
    # the CoolProp flash fails at 33.8 bar, just below the critical pressure
    nitrogen = coolprop_service.CoolPropService("Nitrogen")
    enthalpy = CP.PropsSI("H", "T", 262.0, "P", pressure, "Nitrogen")

    temperature, density = nitrogen.get_temperature_and_density_at_pressure_enthalpy(
        pressure, enthalpy
    )

    # convergence of the flash
    assert temperature == pytest.approx(262.0, rel=1e-8)
    assert density == pytest.approx(
        CP.PropsSI("D", "T", 262.0, "P", pressure, "Nitrogen"), rel=1e-8
    )
