"""Hybrid propellant formulation instances."""

from pathlib import Path

from .base import get_propellant_from_json

_FORMULATIONS_DIR = Path(__file__).parent / "hybrid"

N2O_HTPB = get_propellant_from_json(_FORMULATIONS_DIR / "n2o_htpb.json")
