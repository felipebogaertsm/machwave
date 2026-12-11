"""
Write the figures of `docs/explanations/grain_regression.md`.

Every shape is traced from a Machwave grain segment. Run from the repository root:
`uv run --all-extras python scripts/generate_grain_regression_figures.py`.
"""

import math
import pathlib
from collections.abc import Iterable

import numpy as np
from numpy.typing import NDArray

import machwave.core.conversions as conversions
import machwave.models.grain.base as grain_base
import machwave.models.grain.fmm.contours as fmm_contours
import machwave.models.grain.geometries as geometries

OUTPUT_DIRECTORY = (
    pathlib.Path(__file__).resolve().parent.parent
    / "docs"
    / "assets"
    / "explanations"
    / "grain_regression"
)

PROPELLANT_COLOR = "#cdbb92"
CASING_COLOR = "#454a52"
PORT_COLOR = "#f7f2ea"
BURNING_COLOR = "#e2683c"
TEXT_COLOR = "#3a3f47"
MUTED_COLOR = "#6b7079"
BORDER_COLOR = "#e6e6e6"
MASK_COLOR = "#9aa0a8"

OUTER_DIAMETER = 0.1
LENGTH = 0.2
COARSE_GRID_RESOLUTION = 100

ANIMATION_DURATION = 6.0
ANIMATION_FRAME_COUNT = 30
# the burn runs over this share of the loop, the rest holds the burned-out frame
ANIMATION_BURN_SHARE = 0.82
SOLVE_WEB_LEVEL_COUNT = 8


def write_svg(name: str, width: float, height: float, body: Iterable[str]) -> None:
    """Write an SVG document with a rounded white card behind the body."""
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" '
        f'height="{height:g}" viewBox="0 0 {width:g} {height:g}" '
        'font-family="sans-serif">',
        f'<rect x="0.5" y="0.5" width="{width - 1:g}" height="{height - 1:g}" '
        f'rx="12" fill="#ffffff" stroke="{BORDER_COLOR}"/>',
        *body,
        "</svg>",
    ]
    (OUTPUT_DIRECTORY / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def get_text_element(
    x: float,
    y: float,
    content: str,
    size: float = 13,
    anchor: str = "start",
    color: str = TEXT_COLOR,
) -> str:
    """Return an SVG text element."""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:g}" '
        f'text-anchor="{anchor}" fill="{color}">{content}</text>'
    )


def get_svg_path(
    contours: Iterable[NDArray[np.float64]],
    origin: tuple[float, float],
    scale: float,
    is_closed: bool,
    minimum_step: float = 0.1,
) -> str:
    """
    Return SVG path data for contours given as `(row, column)` node indices.

    Points are rounded to 0.1 px, and a point closer than `minimum_step` [px] to the
    last one kept is dropped.
    """
    commands = []
    for contour in contours:
        points: list[tuple[float, float]] = []
        for row, column in contour:
            point = (
                round(origin[0] + column * scale, 1),
                round(origin[1] + row * scale, 1),
            )
            if not points or math.dist(point, points[-1]) >= minimum_step:
                points.append(point)
        if len(points) < 2:
            continue
        commands.append(
            "M"
            + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)
            + (" Z" if is_closed else "")
        )
    return " ".join(commands)


def get_closed_contours(
    field: NDArray[np.float64], level: float
) -> list[NDArray[np.float64]]:
    """Return the closed contours bounding the region of `field` below `level`."""
    padded_field = np.pad(field, 1, constant_values=float(np.max(field)) + 1.0)
    return [
        contour - 1.0 for contour in fmm_contours.get_iso_contours(padded_field, level)
    ]


def build_star_segment() -> geometries.StarGrainSegment:
    """Return the 5-point star the explanation page uses."""
    return geometries.StarGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        number_of_points=5,
        point_length=0.035,
        point_width=0.012,
    )


def write_sign_figure() -> None:
    """Write the sign step: one cell in 1D, then nodes around a circular port wall."""
    body = []

    # one cell in 1D
    port_node_distance, propellant_node_distance = -0.3, 0.7
    wall_fraction = port_node_distance / (port_node_distance - propellant_node_distance)
    left, right, zero_y, unit = 110.0, 320.0, 150.0, 70.0
    wall_x = left + wall_fraction * (right - left)
    body += [
        get_text_element(30, 30, "One cell", 14),
        f'<line x1="{left - 30}" y1="{zero_y}" x2="{right + 30}" y2="{zero_y}" '
        f'stroke="{MUTED_COLOR}" stroke-width="1"/>',
        get_text_element(right + 34, zero_y + 4, "φ = 0", 12, color=MUTED_COLOR),
        f'<line x1="{left}" y1="{zero_y - port_node_distance * unit}" x2="{right}" '
        f'y2="{zero_y - propellant_node_distance * unit}" stroke="{MUTED_COLOR}" '
        'stroke-width="1.5" stroke-dasharray="5 4"/>',
        f'<line x1="{left}" y1="{zero_y}" x2="{left}" '
        f'y2="{zero_y - port_node_distance * unit}" stroke="{MUTED_COLOR}"/>',
        f'<line x1="{right}" y1="{zero_y}" x2="{right}" '
        f'y2="{zero_y - propellant_node_distance * unit}" stroke="{MUTED_COLOR}"/>',
        f'<circle cx="{left}" cy="{zero_y - port_node_distance * unit:.1f}" r="7" '
        f'fill="{PORT_COLOR}" stroke="{TEXT_COLOR}"/>',
        f'<circle cx="{right}" cy="{zero_y - propellant_node_distance * unit:.1f}" r="7" '
        f'fill="{PROPELLANT_COLOR}" stroke="{TEXT_COLOR}"/>',
        get_text_element(
            left - 12,
            zero_y - port_node_distance * unit + 4,
            'φ<tspan baseline-shift="sub" font-size="9">i</tspan> = −0.3',
            12,
            "end",
        ),
        get_text_element(
            right,
            zero_y - propellant_node_distance * unit - 14,
            'φ<tspan baseline-shift="sub" font-size="9">j</tspan> = +0.7',
            12,
            "middle",
        ),
        f'<line x1="{wall_x:.1f}" y1="{zero_y - 60}" x2="{wall_x:.1f}" '
        f'y2="{zero_y + 60}" stroke="{BURNING_COLOR}" stroke-width="3"/>',
        get_text_element(wall_x, zero_y + 76, f"θ = {wall_fraction:.1f}", 12),
    ]

    # nodes around the wall of a 30.71 mm circular port, 100 nodes
    segment = geometries.MultiPortGrainSegment(
        length=LENGTH,
        outer_diameter=OUTER_DIAMETER,
        port_diameter=0.03071,
        port_radial_count=1,
        port_level_count=1,
        grid_resolution=COARSE_GRID_RESOLUTION,
    )
    node_spacings_per_unit = (COARSE_GRID_RESOLUTION - 1) / 2
    port_distance = segment.get_port_wall_distance() * node_spacings_per_unit
    window_size = 6
    first_row, first_column = 59, 57
    window = port_distance[
        first_row : first_row + window_size, first_column : first_column + window_size
    ]
    origin, spacing = (420.0, 60.0), 44.0
    port_wall_path = get_svg_path(
        fmm_contours.get_iso_contours(window, 0.0), origin, spacing, False
    )
    body += [
        get_text_element(400, 30, "Circular port of 30.71 mm, 100 nodes", 14),
        '<clipPath id="window"><rect x="408" y="48" width="244" height="244"/>'
        "</clipPath>",
        f'<path d="{port_wall_path}" '
        f'fill="none" stroke="{BURNING_COLOR}" stroke-width="3" '
        'clip-path="url(#window)"/>',
    ]
    for row in range(window_size):
        for column in range(window_size):
            wall_distance_in_spacings = float(window[row, column])
            x = origin[0] + column * spacing
            y = origin[1] + row * spacing
            fill = PORT_COLOR if wall_distance_in_spacings < 0 else PROPELLANT_COLOR
            body += [
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{fill}" '
                f'stroke="{TEXT_COLOR}"/>',
                get_text_element(
                    x + 7,
                    y - 7,
                    f"{wall_distance_in_spacings:+.1f}".replace("-", "−"),
                    10,
                ),
            ]

    legend_y = 320.0
    body += [
        f'<line x1="30" y1="{legend_y}" x2="60" y2="{legend_y}" '
        f'stroke="{BURNING_COLOR}" stroke-width="3"/>',
        get_text_element(68, legend_y + 4, "Port wall", 12),
        f'<circle cx="290" cy="{legend_y}" r="5" fill="{PORT_COLOR}" '
        f'stroke="{TEXT_COLOR}"/>',
        get_text_element(300, legend_y + 4, "φ &lt; 0", 12),
        f'<circle cx="360" cy="{legend_y}" r="5" fill="{PROPELLANT_COLOR}" '
        f'stroke="{TEXT_COLOR}"/>',
        get_text_element(370, legend_y + 4, "φ &gt; 0", 12),
        get_text_element(
            30,
            legend_y + 26,
            "φ in node spacings",
            12,
            color=MUTED_COLOR,
        ),
    ]
    write_svg("sign.svg", 680, 360, body)


def draw_inhibit_panel(
    segment: geometries.DGrainSegment, left: float, title: str
) -> list[str]:
    """Return one panel of the inhibit figure: field sign, mask and burning surface."""
    surface = segment.get_initial_burning_surface()
    surface_field = np.asarray(np.ma.getdata(surface), dtype=np.float64)
    excluded_mask = np.ma.getmaskarray(surface)
    size = 190.0
    top = 50.0
    scale = size / (segment.grid_resolution - 1)
    origin = (left, top)
    clip_id = f"panel{int(left)}"
    port_path = get_svg_path(
        get_closed_contours(surface_field, 0.0), origin, scale, True
    )
    mask_path = get_svg_path(
        get_closed_contours(-excluded_mask.astype(np.float64), -0.5),
        origin,
        scale,
        True,
    )
    burning_contours = fmm_contours.get_iso_contours(
        surface_field, 0.0, mask=~excluded_mask
    )
    burning_path = get_svg_path(burning_contours, origin, scale, False)
    return [
        f'<clipPath id="{clip_id}"><rect x="{left - 6}" y="{top - 6}" '
        f'width="{size + 12}" height="{size + 12}"/></clipPath>',
        f'<g clip-path="url(#{clip_id})">',
        f'<rect x="{left - 6}" y="{top - 6}" width="{size + 12}" '
        f'height="{size + 12}" fill="{PROPELLANT_COLOR}"/>',
        f'<path d="{port_path}" fill="{PORT_COLOR}" fill-rule="evenodd"/>',
        f'<path d="{mask_path}" fill="url(#hatch)" fill-rule="evenodd"/>',
        f'<circle cx="{left + size / 2}" cy="{top + size / 2}" r="{size / 2}" '
        f'fill="none" stroke="{CASING_COLOR}" stroke-width="1.5"/>',
        f'<path d="{burning_path}" fill="none" stroke="{BURNING_COLOR}" '
        'stroke-width="3" stroke-linejoin="round"/>',
        "</g>",
        get_text_element(left + size / 2, top + size + 30, title, 13, "middle"),
    ]


def write_inhibit_figure() -> None:
    """Write the inhibit step for a D grain whose slot crosses the casing."""
    cases = [
        ("Outer surface inhibited", grain_base.InhibitedSurfaces()),
        (
            "Outer surface exposed",
            grain_base.InhibitedSurfaces(outer_surface=False),
        ),
        (
            "Port inhibited, outer exposed",
            grain_base.InhibitedSurfaces(outer_surface=False, inner_surface=True),
        ),
    ]
    body = [
        '<defs><pattern id="hatch" width="6" height="6" '
        'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<rect width="6" height="6" fill="#ffffff"/>'
        f'<line x1="0" y1="0" x2="0" y2="6" stroke="{MASK_COLOR}" '
        'stroke-width="2"/></pattern></defs>',
        get_text_element(
            30,
            30,
            "Initial burning surface of a D grain, slot offset 19.37 mm, 100 nodes",
            14,
        ),
    ]
    for index, (title, inhibited_surfaces) in enumerate(cases):
        segment = geometries.DGrainSegment(
            length=LENGTH,
            outer_diameter=OUTER_DIAMETER,
            slot_offset=0.01937,
            inhibited_surfaces=inhibited_surfaces,
            grid_resolution=COARSE_GRID_RESOLUTION,
        )
        body += draw_inhibit_panel(segment, 40.0 + index * 225.0, title)

    legend_y = 305.0
    body += [
        f'<rect x="40" y="{legend_y - 8}" width="16" height="16" '
        f'fill="{PROPELLANT_COLOR}"/>',
        get_text_element(62, legend_y + 5, "Field &gt; 0", 12),
        f'<rect x="150" y="{legend_y - 8}" width="16" height="16" '
        f'fill="{PORT_COLOR}" stroke="{BORDER_COLOR}"/>',
        get_text_element(172, legend_y + 5, "Field &lt; 0", 12),
        f'<rect x="260" y="{legend_y - 8}" width="16" height="16" fill="url(#hatch)"/>',
        get_text_element(282, legend_y + 5, "Masked", 12),
        f'<line x1="360" y1="{legend_y}" x2="390" y2="{legend_y}" '
        f'stroke="{BURNING_COLOR}" stroke-width="3"/>',
        get_text_element(398, legend_y + 5, "Initial burning surface", 12),
    ]
    write_svg("inhibit.svg", 720, 330, body)


def get_color_between(start_color: str, end_color: str, fraction: float) -> str:
    """Return the color a fraction of the way between two hexadecimal colors."""
    start = [int(start_color[i : i + 2], 16) for i in (1, 3, 5)]
    end = [int(end_color[i : i + 2], 16) for i in (1, 3, 5)]
    channels = [round(a + (b - a) * fraction) for a, b in zip(start, end)]
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def write_solve_figure() -> None:
    """Write the solve step: burning fronts of a 5-point star at equal web levels."""
    segment = build_star_segment()
    size = 280.0
    left, top = 30.0, 50.0
    scale = size / (segment.grid_resolution - 1)
    web_thickness = segment.get_web_thickness()
    regression_map = segment.get_regression_map()
    port_path = get_svg_path(
        get_closed_contours(
            np.ma.filled(regression_map, float(np.max(regression_map)) + 1.0), 0.0
        ),
        (left, top),
        scale,
        True,
    )
    center = (left + size / 2, top + size / 2)
    body = [
        get_text_element(30, 30, "Burning front of a 5-point star, 400 nodes", 14),
        '<clipPath id="casing">'
        f'<circle cx="{center[0]}" cy="{center[1]}" r="{size / 2}"/></clipPath>',
        f'<circle cx="{center[0]}" cy="{center[1]}" r="{size / 2 + 6}" '
        f'fill="{CASING_COLOR}"/>',
        f'<circle cx="{center[0]}" cy="{center[1]}" r="{size / 2}" '
        f'fill="{PROPELLANT_COLOR}"/>',
        f'<path d="{port_path}" fill="{PORT_COLOR}" clip-path="url(#casing)"/>',
    ]
    for level_index in reversed(range(SOLVE_WEB_LEVEL_COUNT)):
        web_distance = web_thickness * level_index / SOLVE_WEB_LEVEL_COUNT
        fraction = level_index / (SOLVE_WEB_LEVEL_COUNT - 1)
        color = get_color_between(BURNING_COLOR, CASING_COLOR, fraction)
        width = 3.0 if level_index == 0 else 1.5
        path = get_svg_path(
            segment.get_contours(web_distance), (left, top), scale, False
        )
        body.append(
            f'<path d="{path}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linejoin="round"/>'
        )

    legend_x = 350.0
    level_spacing_mm = conversions.convert_meter_to_millimeter(
        web_thickness / SOLVE_WEB_LEVEL_COUNT
    )
    body += [
        f'<line x1="{legend_x}" y1="90" x2="{legend_x + 30}" y2="90" '
        f'stroke="{BURNING_COLOR}" stroke-width="3"/>',
        get_text_element(legend_x + 38, 94, "Initial burning surface, w = 0", 12),
        f'<line x1="{legend_x}" y1="120" x2="{legend_x + 30}" y2="120" '
        f'stroke="{get_color_between(BURNING_COLOR, CASING_COLOR, 0.6)}" '
        'stroke-width="1.5"/>',
        get_text_element(
            legend_x + 38,
            124,
            f"Front every {level_spacing_mm:.2f} mm of web",
            12,
        ),
        get_text_element(
            legend_x,
            160,
            f"Web thickness "
            f"{conversions.convert_meter_to_millimeter(web_thickness):.2f} mm",
            12,
            color=MUTED_COLOR,
        ),
        get_text_element(
            legend_x,
            180,
            "Fronts past the casing are clipped at it",
            12,
            color=MUTED_COLOR,
        ),
    ]
    write_svg("solve.svg", 640, 360, body)


def get_burned_region_path(
    segment: geometries.StarGrainSegment
    | geometries.RodAndTubeGrainSegment
    | geometries.MultiPortGrainSegment
    | geometries.DGrainSegment,
    web_distance: float,
    origin: tuple[float, float],
    scale: float,
) -> str:
    """Return the region burned at a web distance, before clipping at the casing."""
    regression_map = segment.get_regression_map()
    field = np.ma.filled(regression_map, float(np.max(regression_map)) + 1.0)
    return get_svg_path(
        get_closed_contours(
            np.asarray(field, dtype=np.float64), segment.normalize(web_distance)
        ),
        origin,
        scale,
        True,
        minimum_step=1.0,
    )


def write_geometry_animation() -> None:
    """Write the regression of four 2D geometries as a looping SMIL animation."""
    segments = [
        ("Star", build_star_segment()),
        (
            "Rod and tube",
            geometries.RodAndTubeGrainSegment(
                length=LENGTH,
                outer_diameter=OUTER_DIAMETER,
                rod_outer_diameter=0.01937,
                tube_inner_diameter=0.04071,
            ),
        ),
        (
            "Multi-port",
            geometries.MultiPortGrainSegment(
                length=LENGTH,
                outer_diameter=OUTER_DIAMETER,
                port_diameter=0.01513,
                port_radial_count=3,
                port_level_count=2,
            ),
        ),
        (
            "D-grain",
            geometries.DGrainSegment(
                length=LENGTH, outer_diameter=OUTER_DIAMETER, slot_offset=0.01937
            ),
        ),
    ]
    propellant_radius, casing_width = 64.0, 6.0
    body = []
    for index, (title, segment) in enumerate(segments):
        center_x, center_y = 92.0 + 168.0 * index, 92.0
        origin = (center_x - propellant_radius, center_y - propellant_radius)
        scale = 2 * propellant_radius / (segment.grid_resolution - 1)
        clip_id = f"casing{index}"
        body += [
            f'<clipPath id="{clip_id}"><circle cx="{center_x}" cy="{center_y}" '
            f'r="{propellant_radius}"/></clipPath>',
            f'<circle cx="{center_x}" cy="{center_y}" r="{propellant_radius}" '
            f'fill="{PROPELLANT_COLOR}"/>',
            f'<g clip-path="url(#{clip_id})">',
        ]
        web_thickness = segment.get_web_thickness()
        for frame in range(ANIMATION_FRAME_COUNT + 1):
            web_distance = web_thickness * frame / ANIMATION_FRAME_COUNT
            path = get_burned_region_path(segment, web_distance, origin, scale)
            style = (
                f'fill="{PORT_COLOR}" fill-rule="evenodd" stroke="{BURNING_COLOR}" '
                'stroke-width="2.5" stroke-linejoin="round"'
            )
            if frame == 0:
                body.append(f'<path d="{path}" {style}/>')
                continue
            appear_time = ANIMATION_BURN_SHARE * frame / ANIMATION_FRAME_COUNT
            fade_start = appear_time - ANIMATION_BURN_SHARE / ANIMATION_FRAME_COUNT
            body.append(
                f'<path d="{path}" {style} opacity="0"><animate '
                'attributeName="opacity" values="0;0;1;1" '
                f'keyTimes="0;{fade_start:.4f};{appear_time:.4f};1" '
                f'dur="{ANIMATION_DURATION:g}s" repeatCount="indefinite"/></path>'
            )
        body += [
            "</g>",
            f'<circle cx="{center_x}" cy="{center_y}" '
            f'r="{propellant_radius + casing_width / 2}" fill="none" '
            f'stroke="{CASING_COLOR}" stroke-width="{casing_width}"/>',
            get_text_element(center_x, 190, title, 13, "middle"),
        ]
    write_svg("geometry_animations.svg", 688, 212, body)


def write_closed_form_figure() -> None:
    """Write the burn area of three BATES segments of different length against web."""
    port_diameter = 0.04
    cases = [
        ("Regressive", 2 * port_diameter, MUTED_COLOR),
        ("Neutral", 0.5 * (3 * OUTER_DIAMETER + port_diameter), BURNING_COLOR),
        ("Progressive", 3 * OUTER_DIAMETER - port_diameter, CASING_COLOR),
    ]
    left, top, width, height = 70.0, 50.0, 330.0, 250.0
    ratio_minimum, ratio_maximum = 0.2, 1.4
    sample_count = 61

    def get_point(web_fraction: float, area_ratio: float) -> tuple[float, float]:
        return (
            left + web_fraction * width,
            top
            + (ratio_maximum - area_ratio) / (ratio_maximum - ratio_minimum) * height,
        )

    body = [
        get_text_element(
            30, 30, "Burn area of a BATES segment, 100 mm casing, 40 mm port", 14
        )
    ]
    for tick_index in range(7):
        area_ratio = ratio_minimum + 0.2 * tick_index
        x, y = get_point(0.0, area_ratio)
        body += [
            f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x + width:.1f}" y2="{y:.1f}" '
            f'stroke="{BORDER_COLOR}"/>',
            get_text_element(x - 8, y + 4, f"{area_ratio:.1f}", 11, "end", MUTED_COLOR),
        ]
    for tick_index in range(5):
        web_fraction = 0.25 * tick_index
        x, y = get_point(web_fraction, ratio_minimum)
        body.append(
            get_text_element(x, y + 18, f"{web_fraction:g}", 11, "middle", MUTED_COLOR)
        )
    body += [
        f'<rect x="{left}" y="{top}" width="{width}" height="{height}" fill="none" '
        f'stroke="{MASK_COLOR}"/>',
        get_text_element(
            left + width / 2,
            top + height + 40,
            "Web burned / web thickness",
            12,
            "middle",
        ),
        f'<text x="22" y="{top + height / 2:.1f}" font-size="12" text-anchor="middle" '
        f'fill="{TEXT_COLOR}" transform="rotate(-90 22 {top + height / 2:.1f})">'
        "Burn area / initial burn area</text>",
    ]
    legend_x = left + width + 30
    for case_index, (label, length, color) in enumerate(cases):
        segment = geometries.BatesSegment(
            outer_diameter=OUTER_DIAMETER, core_diameter=port_diameter, length=length
        )
        web_thickness = segment.get_web_thickness()
        initial_burn_area = segment.get_burn_area(0.0)
        points = [
            get_point(
                web_fraction,
                segment.get_burn_area(web_fraction * web_thickness) / initial_burn_area,
            )
            for web_fraction in np.linspace(0.0, 1.0, sample_count)
        ]
        path = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)
        legend_y = 90.0 + 44.0 * case_index
        length_mm = conversions.convert_meter_to_millimeter(length)
        body += [
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" '
            'stroke-linejoin="round"/>',
            f'<line x1="{legend_x}" y1="{legend_y}" x2="{legend_x + 30}" '
            f'y2="{legend_y}" stroke="{color}" stroke-width="2.5"/>',
            get_text_element(legend_x + 38, legend_y + 4, label, 12),
            get_text_element(
                legend_x + 38,
                legend_y + 20,
                f"Length {length_mm:.0f} mm",
                11,
                color=MUTED_COLOR,
            ),
        ]
    write_svg("closed_form.svg", 640, 360, body)


def main() -> None:
    """Write every figure of the grain regression page."""
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    write_closed_form_figure()
    write_sign_figure()
    write_inhibit_figure()
    write_solve_figure()
    write_geometry_animation()


if __name__ == "__main__":
    main()
