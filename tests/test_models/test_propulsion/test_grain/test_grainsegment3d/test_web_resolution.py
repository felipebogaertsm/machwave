import pytest

import machwave.models.grain as grain
from tests.factories import ConicalGrainSegmentFactory, FinocylGrainSegmentFactory

fmm_3d_factories = pytest.mark.parametrize(
    "factory", [ConicalGrainSegmentFactory, FinocylGrainSegmentFactory]
)


@fmm_3d_factories
def test_web_resolution_defaults_to_200(factory):
    assert factory.build().web_resolution == 200


@fmm_3d_factories
def test_web_resolution_forwarded_to_segment(factory):
    assert factory.build(web_resolution=40).web_resolution == 40


def test_burn_area_table_samples_web_resolution_levels():
    segment = ConicalGrainSegmentFactory.build(length=0.05, web_resolution=40)

    # interior levels plus the held areas at zero web and at the web thickness
    interpolator = segment.get_burn_area_interpolator()
    assert len(interpolator.x) == 40 + 2  # type: ignore[attr-defined]


def test_web_resolution_below_one_is_rejected():
    with pytest.raises(
        grain.GrainGeometryError, match="Web resolution must be at least 1, got 0"
    ):
        ConicalGrainSegmentFactory.build(web_resolution=0)
