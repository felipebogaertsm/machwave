# models.feed_systems.tank

!!! note "Requires the `liquid` extra"
    `pip install machwave[liquid]`. Constructing a `Tank` without it raises an `ImportError` naming that command.

Stateless two-phase propellant tank model backed by CoolProp. The `Tank` carries no propellant state: `get_state(line_state)` resolves the fluid at the line state supplied by the caller and returns a frozen `TankFluidState`. It holds the temperature, the pressure from two-phase equilibrium (saturation pressure while liquid is present, single-phase vapour from the real-gas equation of state otherwise), the saturated densities, the density the tank delivers, the liquid mass and whether liquid is still delivered.

A tank runs an energy balance by default.
Its internal energy is a second state variable that the integrator carries beside the mass.
The internal energy starts at `initial_internal_energy` and falls by the enthalpy of the fluid that drains out (`get_outflow_specific_enthalpy(tank_state, mass_drained=...)`).
The tank cools as it drains, and its saturation pressure falls over the burn.
`get_state` on such a tank needs the internal energy as well as the mass, and raises a `ValueError` when it is missing.

Passing `isothermal=True` holds the temperature where the tank was loaded.
A self-pressurizing tank then holds its saturation pressure flat while any liquid remains.

`get_temperature`, `get_pressure`, `get_density`, `get_liquid_mass`, `get_vapor_density` and `is_delivering_liquid` are deprecated and will be removed in 0.12.0.
Each warns and reads the matching attribute of `get_state`.

Tanks are identified by CoolProp fluid name (e.g., `"N2O"`, `"Oxygen"`, `"Hydrogen"`).

::: machwave.models.feed_systems.tank
