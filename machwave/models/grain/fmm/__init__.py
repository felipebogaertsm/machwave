"""
Fast Marching Method (FMM) grain geometry models.

Supports both 2D and 3D geometries.

References:
    https://math.berkeley.edu/~sethian/2006/Explanations/fast_marching_explain.html
"""

__all__ = [
    "DEFAULT_GRID_RESOLUTION_2D",
    "DEFAULT_GRID_RESOLUTION_3D",
    "DEFAULT_WEB_RESOLUTION_2D",
    "DEFAULT_WEB_RESOLUTION_3D",
    "MINIMUM_GRID_RESOLUTION_2D",
    "MINIMUM_GRID_RESOLUTION_3D",
    "FMMGrainSegment",
    "FMMGrainSegment2D",
    "FMMGrainSegment3D",
]

from machwave.models.grain.fmm._2d import (
    DEFAULT_GRID_RESOLUTION_2D,
    DEFAULT_WEB_RESOLUTION_2D,
    MINIMUM_GRID_RESOLUTION_2D,
    FMMGrainSegment2D,
)
from machwave.models.grain.fmm._3d import (
    DEFAULT_GRID_RESOLUTION_3D,
    DEFAULT_WEB_RESOLUTION_3D,
    MINIMUM_GRID_RESOLUTION_3D,
    FMMGrainSegment3D,
)
from machwave.models.grain.fmm.base import FMMGrainSegment
