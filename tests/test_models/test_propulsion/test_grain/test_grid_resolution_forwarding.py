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

fmm_factories = pytest.mark.parametrize(
    "factory",
    [
        StarGrainSegmentFactory,
        WagonWheelGrainSegmentFactory,
        RodAndTubeGrainSegmentFactory,
        MultiPortGrainSegmentFactory,
        DGrainSegmentFactory,
        ConicalGrainSegmentFactory,
        FinocylGrainSegmentFactory,
    ],
)


@fmm_factories
def test_grid_resolution_forwarded_to_segment(factory):
    """
    The constructor forwards grid_resolution to the FMM base instead of dropping it.
    """
    segment = factory.build(grid_resolution=120)
    assert segment.grid_resolution == 120


@pytest.mark.parametrize(
    "factory",
    [
        StarGrainSegmentFactory,
        WagonWheelGrainSegmentFactory,
        RodAndTubeGrainSegmentFactory,
        MultiPortGrainSegmentFactory,
        DGrainSegmentFactory,
    ],
)
def test_2d_grid_resolution_defaults_to_800(factory):
    segment = factory.build()
    assert segment.grid_resolution == grain_fmm.DEFAULT_GRID_RESOLUTION_2D == 800


@pytest.mark.parametrize(
    "factory", [ConicalGrainSegmentFactory, FinocylGrainSegmentFactory]
)
def test_3d_grid_resolution_defaults_to_100(factory):
    segment = factory.build()
    assert segment.grid_resolution == grain_fmm.DEFAULT_GRID_RESOLUTION_3D == 100
