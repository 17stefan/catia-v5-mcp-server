"""Placement math used by catia_set_component_position / delmia_apply_layout."""

import itertools
import math

import pytest

from catia_mcp.tools.assembly import _euler_deg, _rotation


def _matrix(rx, ry, rz, origin=(0.0, 0.0, 0.0)):
    rot = _rotation(rx, ry, rz)
    return [rot[i][j] for j in range(3) for i in range(3)] + list(origin)


def test_rz_90_maps_x_axis_to_y():
    m = _matrix(0, 0, 90)
    assert m[0:3] == pytest.approx([0, 1, 0], abs=1e-12)  # X axis -> +Y
    assert m[3:6] == pytest.approx([-1, 0, 0], abs=1e-12)  # Y axis -> -X
    assert m[6:9] == pytest.approx([0, 0, 1], abs=1e-12)


@pytest.mark.parametrize(
    "angles",
    list(itertools.product((-150, -45, 0, 30, 120), (-60, 0, 45), (-170, -90, 0, 90, 135))),
)
def test_euler_round_trip(angles):
    assert _euler_deg(_matrix(*angles)) == pytest.approx(angles, abs=1e-6)


def test_rotation_is_orthonormal():
    m = _matrix(17, -33, 251)
    axes = [m[0:3], m[3:6], m[6:9]]
    for a, b in itertools.product(range(3), repeat=2):
        dot = sum(x * y for x, y in zip(axes[a], axes[b]))
        assert dot == pytest.approx(1.0 if a == b else 0.0, abs=1e-12)
    assert math.isclose(_euler_deg(m)[2], 251 - 360, abs_tol=1e-6)


def test_layout_toolset_is_small_and_complete(monkeypatch):
    from catia_mcp.server import LAYOUT_TOOLS, CATIAMCPServer

    full = CATIAMCPServer()
    assert LAYOUT_TOOLS <= set(full._tool_router), LAYOUT_TOOLS - set(full._tool_router)
    monkeypatch.setenv("CATIA_MCP_TOOLSET", "layout")
    small = CATIAMCPServer()
    assert set(small._tool_router) == LAYOUT_TOOLS
    assert len(LAYOUT_TOOLS) <= 40
