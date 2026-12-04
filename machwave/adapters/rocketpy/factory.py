import typing

import machwave.adapters.rocketpy.base as rocketpy_base
import machwave.adapters.rocketpy.generic_motor as rocketpy_generic_motor
import machwave.adapters.rocketpy.solid_motor as rocketpy_solid_motor
import machwave.models.grain.geometries as grain_geometries
import machwave.models.motors as motors_models

if typing.TYPE_CHECKING:
    import machwave.models.grain as grain_models
    import machwave.simulation.biliquid.results as biliquid_results
    import machwave.simulation.solid.results as solid_results


def _is_supported_by_solid_motor(grain: "grain_models.Grain") -> bool:
    if not grain.segments:
        raise ValueError("Grain must have at least one segment, got 0")
    return (
        isinstance(grain.segments[0], grain_geometries.BatesSegment)
        and not grain.get_segment_mismatches()
    )


def create_rocketpy_motor(
    motor: motors_models.Motor,
    simulation_result: (
        "solid_results.SolidSimulationResult | biliquid_results.BiliquidSimulationResult"
    ),
) -> rocketpy_base.RocketPyMotorAdapter[typing.Any]:
    """
    Adapt a motor to the RocketPy motor class that can model it.

    Args:
        motor: The machwave solid motor or biliquid engine.
        simulation_result: The machwave simulation result.

    Returns:
        A RocketPy SolidMotor for a grain of identical BATES segments, or a RocketPy
        GenericMotor for any other grain and for a biliquid engine.

    Raises:
        ValueError: If a solid motor's grain has no segments.
    """
    if isinstance(motor, motors_models.SolidMotor) and _is_supported_by_solid_motor(
        motor.grain
    ):
        return rocketpy_solid_motor.RocketPySolidMotorAdapter(
            motor=motor,
            simulation_result=typing.cast(
                "solid_results.SolidSimulationResult", simulation_result
            ),
        )
    return rocketpy_generic_motor.RocketPyGenericMotorAdapter(
        motor=motor, simulation_result=simulation_result
    )
