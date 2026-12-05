"""RocketPy motor built from a machwave solid motor and its simulation result."""

import functools
import typing

import numpy as np
import numpy.typing as npt

import machwave.common.extras as extras
import machwave.core.conversions as conversions
import machwave.models.motors as motors_models

try:
    import rocketpy
except ImportError as e:  # pragma: no cover - exercised only without rocketpy
    raise extras.MissingOptionalDependencyError("rocketpy", extras.ROCKETPY) from e

if typing.TYPE_CHECKING:
    import machwave.simulation.biliquid.results as biliquid_results
    import machwave.simulation.solid.results as solid_results


ROCKETPY_MOTOR_COORDINATE_SYSTEM = "nozzle_to_combustion_chamber"
RESHAPE_THRUST_CURVE = False
INTERPOLATION_METHOD = "linear"
# past the last simulated time the propellant mass holds and nothing flows
PROPELLANT_MASS_EXTRAPOLATION = "constant"
MASS_FLOW_RATE_EXTRAPOLATION = "zero"

ROCKETPY_TO_MACHWAVE_AXIS = (1, 2, 0)

AdaptedSimulationResult: typing.TypeAlias = (
    "solid_results.SolidSimulationResult | biliquid_results.BiliquidSimulationResult"
)


# rocketpy leaves its abstract properties unannotated, so pyright infers None
class RocketPyMotorAdapter(rocketpy.Motor):
    """
    Adapter to use a simulation result and motor as a RocketPy Motor.

    Accepts a solid motor of any grain geometry, or a biliquid engine whose tanks are
    all placed. The propellant mass, center of mass and inertia come from the
    simulation result, so RocketPy models no grain and no tank.
    """

    def __init__(
        self,
        motor: motors_models.Motor,
        simulation_result: AdaptedSimulationResult,
    ) -> None:
        """
        Initialize the adapter.

        Args:
            motor: The machwave solid motor or biliquid engine.
            simulation_result: The machwave simulation result.

        Raises:
            ValueError: If the thrust chamber has no dry mass properties, or if a
                biliquid engine has a line without a tank placement or a result
                without a propellant center of mass.
        """
        if isinstance(motor, motors_models.BiliquidEngine):
            if not motor.feed_system.has_tank_placements:
                raise ValueError(
                    "RocketPy's flight simulation requires a tank placement on "
                    "every propellant line"
                )
            if np.isnan(simulation_result.propellant_cog[:, 0]).all():
                raise ValueError(
                    "RocketPy's flight simulation requires the propellant center "
                    "of mass, got NaN at every time step of the simulation result"
                )

        self.motor = motor
        self.simulation_result = simulation_result

        super().__init__(**self._get_rocketpy_attributes())

    def _get_rocketpy_attributes(self) -> dict[str, typing.Any]:
        """Extract motor attributes and time series compatible with RocketPy."""
        time = self.simulation_result.time
        thrust = self.simulation_result.thrust

        thrust_chamber = self.motor.thrust_chamber
        nozzle = thrust_chamber.nozzle

        thrust_source = np.column_stack((time, thrust))

        dry_mass_properties = thrust_chamber.dry_mass_properties
        if dry_mass_properties is None:
            raise ValueError(
                "RocketPy's flight simulation requires the thrust chamber's dry mass "
                "properties, but thrust_chamber.dry_mass_properties is None"
            )

        # Both machwave and RocketPy use nozzle exit as origin, positive toward the
        # bulkhead ("nozzle_to_combustion_chamber" orientation).
        center_of_gravity = dry_mass_properties.center_of_gravity_coordinate
        center_of_dry_mass_position = center_of_gravity[0]

        dry_inertia = tuple(dry_mass_properties.moment_of_inertia)

        return {
            "thrust_source": thrust_source,
            "dry_inertia": dry_inertia,
            "nozzle_radius": nozzle.outlet_diameter / 2,
            "center_of_dry_mass_position": center_of_dry_mass_position,
            "dry_mass": dry_mass_properties.dry_mass,
            "nozzle_position": 0.0,
            "burn_time": (time[0], self.simulation_result.thrust_time),
            "reshape_thrust_curve": RESHAPE_THRUST_CURVE,
            "interpolation_method": INTERPOLATION_METHOD,
            "coordinate_system_orientation": ROCKETPY_MOTOR_COORDINATE_SYSTEM,
            "reference_pressure": self.simulation_result.exit_pressure[0],
        }

    @property
    def exhaust_velocity(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return exhaust velocity as a function of time.

        The effective exhaust velocity of the result's specific impulse, held constant
        over the burn. NaN if no propellant was expelled. RocketPy requires it, but it
        no longer drives the propellant mass.

        Returns:
            Exhaust velocity [m/s] as a function of time.
        """
        exhaust_velocity = rocketpy.Function(
            conversions.convert_specific_impulse_to_exhaust_velocity(
                self.simulation_result.specific_impulse
            )
        )
        return exhaust_velocity.set_discrete_based_on_model(self.thrust)

    @property
    def propellant_initial_mass(self) -> float:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Return the initial propellant mass [kg]."""
        return self.simulation_result.initial_propellant_mass

    @functools.cached_property
    def propellant_mass(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return the simulated propellant mass over time.

        Replaces RocketPy's propellant mass, which integrates thrust over a constant
        exhaust velocity.

        Returns:
            `rocketpy.Function` with (time, mass) data [kg].
        """
        mass_over_time = np.column_stack(
            (self.simulation_result.time, self.simulation_result.propellant_mass)
        )
        return rocketpy.Function(
            mass_over_time,
            interpolation=INTERPOLATION_METHOD,
            extrapolation=PROPELLANT_MASS_EXTRAPOLATION,
        )

    @functools.cached_property
    def total_mass_flow_rate(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return the propellant mass flow rate over time.

        Exact derivative of the linearly interpolated propellant mass: one constant
        slope per time step. It is negative while the propellant burns, as RocketPy
        expects.

        Returns:
            `rocketpy.Function` with (time, mass flow rate) data [kg/s].
        """
        time = self.simulation_result.time
        slope = np.diff(self.simulation_result.propellant_mass) / np.diff(time)
        # end each step one float before the next node to hold its slope
        step_start = np.column_stack((time[:-1], slope))
        step_end = np.column_stack((np.nextafter(time[1:], -np.inf), slope))
        mass_flow_rate_over_time = np.stack((step_start, step_end), axis=1).reshape(
            -1, 2
        )
        return rocketpy.Function(
            mass_flow_rate_over_time,
            interpolation=INTERPOLATION_METHOD,
            extrapolation=MASS_FLOW_RATE_EXTRAPOLATION,
        )

    @property
    def mass_flow_rate(self) -> rocketpy.Function:
        """
        Return the propellant mass flow rate as a function of time.

        Returns the same curve as `total_mass_flow_rate`. RocketPy's
        `solid_propulsion` equations of motion read it.

        Returns:
            Time derivative of the propellant mass [kg/s] as a function of time.
        """
        return self.total_mass_flow_rate

    @property
    def center_of_propellant_mass(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return the propellant center of mass axial position over time.

        Uses pre-computed values from the simulation result, extracts the
        x-coordinate (axial position) from the propellant's center of gravity
        over time, already measured from the nozzle exit.

        Returns:
            `rocketpy.Function` with (time, position) data [m].
        """
        time = self.simulation_result.time
        center_positions = np.asarray(
            self.simulation_result.propellant_cog[:, 0],
            dtype=np.float64,
        ).copy()

        # Replace NaN/Inf values with last valid value (propellant burned out)
        mask = np.isfinite(center_positions)
        if not mask.all():
            last_valid_idx = np.where(mask)[0][-1] if mask.any() else 0
            center_positions[~mask] = center_positions[last_valid_idx]

        data = np.column_stack((time, center_positions))
        return rocketpy.Function(data)

    def _get_inertia_tensor_over_time(self) -> npt.NDArray[np.float64]:
        """
        Return pre-computed inertia tensors from the simulation result.

        Returns:
            Array of shape `(n_timesteps, 3, 3)` containing inertia tensors.
        """
        tensors = np.asarray(
            self.simulation_result.propellant_moi,
            dtype=np.float64,
        ).copy()

        # Replace NaN/Inf values with last valid tensor (propellant burned out)
        for i in range(tensors.shape[0]):
            if not np.isfinite(tensors[i]).all():
                if i > 0:
                    tensors[i] = tensors[i - 1]
                else:
                    tensors[i] = np.zeros((3, 3))

        return tensors

    def _get_propellant_inertia_component(self, i: int, j: int) -> rocketpy.Function:
        """
        Return a single component of the propellant inertia tensor over time.

        Args:
            i: First RocketPy index (0, 1, or 2).
            j: Second RocketPy index (0, 1, or 2).

        Returns:
            `rocketpy.Function` with (time, I_ij) data [kg-m^2].
        """
        time = self.simulation_result.time
        inertia_tensors = self._get_inertia_tensor_over_time()
        I_values = inertia_tensors[
            :, ROCKETPY_TO_MACHWAVE_AXIS[i], ROCKETPY_TO_MACHWAVE_AXIS[j]
        ]
        data = np.column_stack((time, I_values))
        return rocketpy.Function(data)

    @property
    def propellant_I_11(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_11` (`I_xx`) of the propellant over time.

        Inertia relative to the e_1 axis (perpendicular to motor body axis), centered at
        the instantaneous propellant center of mass.

        Returns:
            `rocketpy.Function` with (time, I_11) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(0, 0)

    @property
    def propellant_I_12(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_12` (`I_xy`) of the propellant over time.

        Returns:
            `rocketpy.Function` with (time, I_12) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(0, 1)

    @property
    def propellant_I_13(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_13` (`I_xz`) of the propellant over time.

        Returns:
            `rocketpy.Function` with (time, I_13) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(0, 2)

    @property
    def propellant_I_22(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_22` (`I_yy`) of the propellant over time.

        Inertia relative to the e_2 axis (perpendicular to motor body axis), centered at
        the instantaneous propellant center of mass.

        Returns:
            `rocketpy.Function` with (time, I_22) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(1, 1)

    @property
    def propellant_I_23(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_23` (`I_yz`) of the propellant over time.

        Returns:
            `rocketpy.Function` with (time, I_23) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(1, 2)

    @property
    def propellant_I_33(self) -> rocketpy.Function:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        Return inertia tensor `I_33` (`I_zz`) of the propellant over time.

        Inertia relative to the e_3 axis (motor body axis), centered at the
        instantaneous propellant center of mass.

        Returns:
            `rocketpy.Function` with (time, I_33) data [kg-m^2].
        """
        return self._get_propellant_inertia_component(2, 2)
