import pytest

import machwave.models.grain.fmm as grain_fmm
from tests.factories import (
    ConicalGrainSegmentFactory,
    DGrainSegmentFactory,
    FinocylGrainSegmentFactory,
    MultiPortGrainSegmentFactory,
    RodAndTubeGrainSegmentFactory,
    StarGrainSegmentFactory,
    WagonWheelGrainSegmentFactory,
)

TWO_D_FACTORIES = [
    StarGrainSegmentFactory,
    WagonWheelGrainSegmentFactory,
    RodAndTubeGrainSegmentFactory,
    MultiPortGrainSegmentFactory,
    DGrainSegmentFactory,
]
THREE_D_FACTORIES = [ConicalGrainSegmentFactory, FinocylGrainSegmentFactory]


@pytest.mark.parametrize("factory", TWO_D_FACTORIES + THREE_D_FACTORIES)
def test_grid_resolution_forwarded_to_segment(factory):
    """
    The constructor forwards grid_resolution to the FMM base instead of dropping it.
    """
    segment = factory.build(grid_resolution=120)
    assert segment.grid_resolution == 120


@pytest.mark.parametrize("factory", TWO_D_FACTORIES)
def test_2d_grid_resolution_defaults_to_the_2d_default(factory):
    assert factory.build().grid_resolution == grain_fmm.DEFAULT_2D_GRID_RESOLUTION


@pytest.mark.parametrize("factory", THREE_D_FACTORIES)
def test_3d_grid_resolution_defaults_to_the_base_default(factory):
    assert factory.build().grid_resolution == grain_fmm.DEFAULT_3D_GRID_RESOLUTION
