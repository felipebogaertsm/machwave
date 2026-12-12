"""
Fast Marching Method (FMM) grain geometry models.

Supports both 2D and 3D geometries, as well as STL meshes.

References:
    Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods (2nd ed.).
    Cambridge University Press. Ch. 8 (pp. 86-101).

    https://math.berkeley.edu/~sethian/2006/Explanations/fast_marching_explain.html
"""

__all__ = [
    "DEFAULT_2D_GRID_RESOLUTION",
    "DEFAULT_3D_GRID_RESOLUTION",
    "MINIMUM_GRID_RESOLUTION",
    "FMMGrainSegment",
    "FMMGrainSegment2D",
    "FMMGrainSegment3D",
    "FMMSTLGrainSegment",
]

from machwave.models.grain.fmm._2d import FMMGrainSegment2D
from machwave.models.grain.fmm._3d import FMMGrainSegment3D
from machwave.models.grain.fmm.base import (
    DEFAULT_2D_GRID_RESOLUTION,
    DEFAULT_3D_GRID_RESOLUTION,
    MINIMUM_GRID_RESOLUTION,
    FMMGrainSegment,
)

# stl reads the 3D class and the default resolution from this package namespace, so
# it loads after them.
# isort: split
from machwave.models.grain.fmm.stl import FMMSTLGrainSegment
