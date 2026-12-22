from __future__ import annotations

from typing import Any

import machwave.models.feed_systems as feed_systems_models
import machwave.models.feed_systems.regulated_tank as regulated_tank_models
import machwave.models.feed_systems.tank as tank_models
import machwave.models.propellants as propellants_models
import machwave.models.propellants.components as propellant_components


class TankFactory:
    @classmethod
    def build(cls, **overrides: Any) -> tank_models.Tank:
        kwargs: dict[str, Any] = dict(
            fluid_name="N2O",
            volume=0.01,
            temperature=propellant_components.CEA_REFERENCE_TEMPERATURE,
            initial_fluid_mass=5.0,
        )
        kwargs.update(overrides)
        return tank_models.Tank(**kwargs)


class IdealPressureRegulatorFactory:
    @classmethod
    def build(cls, **overrides: Any) -> regulated_tank_models.IdealPressureRegulator:
        kwargs: dict[str, Any] = dict(
            setpoint_pressure=7.0e6,
            pressurant_name="Nitrogen",
            delivery_temperature=293.15,
        )
        kwargs.update(overrides)
        return regulated_tank_models.IdealPressureRegulator(**kwargs)


class RegulatedTankFactory:
    @classmethod
    def build(cls, **overrides: Any) -> regulated_tank_models.RegulatedTank:
        regulator = (
            overrides.pop("regulator", None) or IdealPressureRegulatorFactory.build()
        )
        kwargs: dict[str, Any] = dict(
            fluid_name="N2O",
            volume=0.01,
            temperature=propellant_components.CEA_REFERENCE_TEMPERATURE,
            initial_fluid_mass=5.0,
            regulator=regulator,
        )
        kwargs.update(overrides)
        return regulated_tank_models.RegulatedTank(**kwargs)


class TankPlacementFactory:
    @classmethod
    def build(cls, **overrides: Any) -> feed_systems_models.TankPlacement:
        kwargs: dict[str, Any] = dict(
            inner_diameter=0.2,
            nozzle_exit_to_aft_end_distance=0.3,
        )
        kwargs.update(overrides)
        return feed_systems_models.TankPlacement(**kwargs)


class QuadraticLossFactory:
    @classmethod
    def build(cls, **overrides: Any) -> feed_systems_models.QuadraticLoss:
        kwargs: dict[str, Any] = dict(loss_coefficient=5.0, flow_area=2.0e-5)
        kwargs.update(overrides)
        return feed_systems_models.QuadraticLoss(**kwargs)


class PropellantLineFactory:
    @classmethod
    def build(cls, **overrides: Any) -> feed_systems_models.PropellantLine:
        tank = overrides.pop("tank", None) or TankFactory.build()
        kwargs: dict[str, Any] = dict(
            name="oxidizer",
            role=propellants_models.ComponentRole.OXIDIZER,
            tank=tank,
        )
        kwargs.update(overrides)
        return feed_systems_models.PropellantLine(**kwargs)


class SingleLinePressureFedFeedSystemFactory:
    @classmethod
    def build(
        cls, **overrides: Any
    ) -> feed_systems_models.SingleLinePressureFedFeedSystem:
        line = overrides.pop("line", None) or PropellantLineFactory.build()
        kwargs: dict[str, Any] = dict(line=line)
        kwargs.update(overrides)
        return feed_systems_models.SingleLinePressureFedFeedSystem(**kwargs)


class StackedTankPressureFedFeedSystemFactory:
    @classmethod
    def build(
        cls, **overrides: Any
    ) -> feed_systems_models.StackedTankPressureFedFeedSystem:
        oxidizer_tank = overrides.pop("oxidizer_tank", None) or TankFactory.build(
            fluid_name="N2O", initial_fluid_mass=5.0
        )
        fuel_tank = overrides.pop("fuel_tank", None) or TankFactory.build(
            fluid_name="Ethanol", volume=0.008, initial_fluid_mass=3.0, isothermal=True
        )
        kwargs: dict[str, Any] = dict(
            oxidizer_tank=oxidizer_tank,
            fuel_tank=fuel_tank,
        )
        kwargs.update(overrides)
        return (
            feed_systems_models.StackedTankPressureFedFeedSystem.from_oxidizer_and_fuel(
                **kwargs
            )
        )
