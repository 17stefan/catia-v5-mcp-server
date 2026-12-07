"""Assembly tools for CATIA V5.

Product/Assembly management: add components, constraints (Fix, Coincidence,
Contact, Offset, Angle), move components, and manage the product tree.
"""

from __future__ import annotations

import json
import math
from typing import Any

from catia_mcp.connection import CATIAConnection

# Position.GetComponents fills a caller-owned array; through pywin32 late
# binding the array (and the returned tuple) stays all zeros on V5-6R2022
# (DELMIA B32), so the position is read inside CATIA via VBScript instead.
# Matrix layout: [0:3] X axis, [3:6] Y axis, [6:9] Z axis, [9:12] origin (mm).
_POSITION_VBS = """
Function catia_mcp_pos(oProduct)
    Dim m(11)
    oProduct.Position.GetComponents m
    catia_mcp_pos = m
End Function
"""

_IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]


def _rotation(rx_deg: float, ry_deg: float, rz_deg: float) -> list[list[float]]:
    """Rotation matrix R = Rz * Ry * Rx (row-major), angles in degrees."""
    rx, ry, rz = (math.radians(a) for a in (rx_deg, ry_deg, rz_deg))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return [
        [cy * cz, cz * sx * sy - cx * sz, sx * sz + cx * cz * sy],
        [cy * sz, cx * cz + sx * sy * sz, cx * sy * sz - cz * sx],
        [-sy, cy * sx, cx * cy],
    ]


def _euler_deg(m: list[float]) -> tuple[float, float, float]:
    """(rx, ry, rz) in degrees for R = Rz * Ry * Rx stored column-wise in m[0:9]."""
    r00, r10, r20 = m[0], m[1], m[2]
    r21, r22 = m[5], m[8]
    ry = -math.asin(max(-1.0, min(1.0, r20)))
    rz = math.atan2(r10, r00)
    rx = math.atan2(r21, r22)
    return tuple(round(math.degrees(a), 3) + 0.0 for a in (rx, ry, rz))


class AssemblyTools:
    """Tools for assembly (Product) operations in CATIA V5."""

    def __init__(self, connection: CATIAConnection) -> None:
        self.conn = connection

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "catia_add_component",
                "description": (
                    "Add an existing CATPart or CATProduct file as a component in the active assembly. "
                    "The component is inserted at the origin."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Full path to the .CATPart or .CATProduct file to add",
                        },
                    },
                    "required": ["file_path"],
                },
            },
            {
                "name": "catia_add_new_part",
                "description": (
                    "Create a new empty Part directly inside the active assembly. "
                    "Returns the name of the created component."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Name for the new part component",
                        },
                    },
                },
            },
            {
                "name": "catia_fix_constraint",
                "description": (
                    "Fix a component in place (remove all degrees of freedom). "
                    "Typically applied to the base/reference component."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Name of the component to fix",
                        },
                    },
                    "required": ["component_name"],
                },
            },
            {
                "name": "catia_coincidence_constraint",
                "description": (
                    "Create a Coincidence constraint between one geometry element of each "
                    "of two components (plane to plane, line to line, point to point). "
                    "Two coincident axis lines leave the rotation about that axis free, "
                    "which is how a hinge is assembled."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2"],
                },
            },
            {
                "name": "catia_offset_constraint",
                "description": (
                    "Create an Offset constraint between one planar or linear element of each "
                    "of two components. Maintains a constant distance between them."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                        "offset": {
                            "type": "number",
                            "description": "Offset distance in mm",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2", "offset"],
                },
            },
            {
                "name": "catia_angle_constraint",
                "description": "Create an Angle constraint between one geometry element (plane or line) of each of two components.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component1": {
                            "type": "string",
                            "description": "Name of first component",
                        },
                        "component2": {
                            "type": "string",
                            "description": "Name of second component",
                        },
                        "element1": {
                            "type": "string",
                            "description": "Geometry element on component1, as named in its tree: an origin plane ('xy plane') or wireframe in a geometrical set ('KinGeo/Line.1')",
                        },
                        "element2": {
                            "type": "string",
                            "description": "Geometry element on component2, same naming",
                        },
                        "angle": {
                            "type": "number",
                            "description": "Angle in degrees",
                        },
                    },
                    "required": ["component1", "component2", "element1", "element2", "angle"],
                },
            },
            {
                "name": "catia_move_component",
                "description": (
                    "Move a component by translation and/or rotation. "
                    "Translation in mm, rotation in degrees."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Name of the component to move",
                        },
                        "tx": {"type": "number", "description": "Translation X (mm)", "default": 0},
                        "ty": {"type": "number", "description": "Translation Y (mm)", "default": 0},
                        "tz": {"type": "number", "description": "Translation Z (mm)", "default": 0},
                        "rx": {"type": "number", "description": "Rotation around X (degrees)", "default": 0},
                        "ry": {"type": "number", "description": "Rotation around Y (degrees)", "default": 0},
                        "rz": {"type": "number", "description": "Rotation around Z (degrees)", "default": 0},
                    },
                    "required": ["component_name"],
                },
            },
            {
                "name": "catia_set_component_position",
                "description": (
                    "Place a component at an ABSOLUTE position and orientation in the active "
                    "assembly (replaces its current placement). Position in mm, rotations in "
                    "degrees, applied as Rz * Ry * Rx about the component's own origin. "
                    "Use this for factory layouts: x/y on the floor, rz for the heading."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "component_name": {
                            "type": "string",
                            "description": "Name of the component to place",
                        },
                        "x": {"type": "number", "description": "Origin X (mm)", "default": 0},
                        "y": {"type": "number", "description": "Origin Y (mm)", "default": 0},
                        "z": {"type": "number", "description": "Origin Z (mm)", "default": 0},
                        "rx": {"type": "number", "description": "Rotation around X (degrees)", "default": 0},
                        "ry": {"type": "number", "description": "Rotation around Y (degrees)", "default": 0},
                        "rz": {"type": "number", "description": "Rotation around Z (degrees)", "default": 0},
                    },
                    "required": ["component_name"],
                },
            },
            {
                "name": "catia_list_components",
                "description": (
                    "List all components in the active assembly/product with their names, "
                    "positions (mm) and rotations (degrees, Rz * Ry * Rx)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "catia_list_constraints",
                "description": "List all assembly constraints in the active product.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        match tool_name:
            case "catia_add_component":
                return self._add_component(arguments["file_path"])
            case "catia_add_new_part":
                return self._add_new_part(arguments.get("name"))
            case "catia_fix_constraint":
                return self._fix_constraint(arguments["component_name"])
            case "catia_coincidence_constraint":
                return self._coincidence_constraint(arguments)
            case "catia_offset_constraint":
                return self._offset_constraint(arguments)
            case "catia_angle_constraint":
                return self._angle_constraint(arguments)
            case "catia_move_component":
                return self._move_component(arguments)
            case "catia_set_component_position":
                return self._set_component_position(arguments)
            case "catia_list_components":
                return self._list_components()
            case "catia_list_constraints":
                return self._list_constraints()
            case _:
                raise ValueError(f"Unknown assembly tool: {tool_name}")

    def _add_component(self, file_path: str) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        component = products.AddComponentsFromFiles(
            [file_path], "All"
        )
        self.conn.refresh_display()
        return f"Component added from: {file_path}"

    def _add_new_part(self, name: str | None = None) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        new_product = products.AddNewProduct("Part")
        if name:
            new_product.Name = name
        self.conn.refresh_display()
        return f"New Part component created in assembly: '{new_product.Name}'"

    # CatConstraintType (same enum as the sketcher): Reference (fix) = 0,
    # Distance (offset) = 1, On (coincidence) = 2, Angle = 6.
    _CST_FIX = 0
    _CST_OFFSET = 1
    _CST_COINCIDENCE = 2
    _CST_ANGLE = 6

    @staticmethod
    def _element_reference(product: Any, component_name: str, element: str) -> Any:
        """Reference to a geometry element of a component instance.

        Assembly constraints take References resolved from the root product
        by name: "<Root>/<Instance>/!<element path>", e.g. "!xy plane" or
        "!KinGeo/Line.1" (the route field-verified for DMU joints on B30).
        """
        component = product.Products.Item(component_name)
        element = element.strip().lstrip("/!")
        path = f"{product.Name}/{component.Name}/!{element}"
        try:
            return product.CreateReferenceFromName(path)
        except Exception as error:
            raise RuntimeError(
                f"Cannot resolve element '{element}' on component '{component_name}' "
                f"(reference path '{path}'): {error}. Use an origin plane ('xy plane', "
                "'yz plane', 'zx plane') or wireframe in a geometrical set "
                "('GeoSet/Line.1'), spelled exactly as in the specification tree."
            ) from error

    def _element_pair(self, product: Any, args: dict[str, Any], kind: str) -> tuple[Any, Any]:
        missing = [key for key in ("element1", "element2") if not args.get(key)]
        if missing:
            raise ValueError(
                f"{kind} constraint requires 'element1' and 'element2': the geometry "
                "elements to relate on each component (e.g. 'xy plane', 'KinGeo/Line.1'). "
                "To lock a whole component in place use catia_fix_constraint."
            )
        return (
            self._element_reference(product, args["component1"], args["element1"]),
            self._element_reference(product, args["component2"], args["element2"]),
        )

    def _fix_constraint(self, component_name: str) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")

        component = product.Products.Item(component_name)
        try:
            # Documented form: a Reference to the instance itself.
            path = f"{product.Name}/{component.Name}/!{product.Name}/{component.Name}/"
            target = product.CreateReferenceFromName(path)
            cst = constraints.AddMonoEltCst(self._CST_FIX, target)
        except Exception:
            cst = constraints.AddMonoEltCst(self._CST_FIX, component)
        try:
            cst.Name = f"Fix.{component_name}"
        except Exception:
            pass

        self.conn.refresh_display()
        return f"Fix constraint applied to '{component_name}'"

    def _update_product(self, product: Any, cst: Any) -> str:
        """Solve the assembly; report honestly when CATIA cannot."""
        try:
            product.Update()
            return ""
        except Exception as error:
            return (
                f" WARNING: constraint '{cst.Name}' was created but the assembly update "
                f"failed ({error}); it may be over-constrained or unsolvable as defined."
            )

    def _coincidence_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Coincidence")

        cst = constraints.AddBiEltCst(self._CST_COINCIDENCE, ref1, ref2)
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Coincidence constraint '{cst.Name}' created between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _offset_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Offset")

        cst = constraints.AddBiEltCst(self._CST_OFFSET, ref1, ref2)
        cst.Dimension.Value = args["offset"]
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Offset constraint '{cst.Name}': {args['offset']} mm between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _angle_constraint(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")
        ref1, ref2 = self._element_pair(product, args, "Angle")

        cst = constraints.AddBiEltCst(self._CST_ANGLE, ref1, ref2)
        cst.Dimension.Value = args["angle"]
        note = self._update_product(product, cst)
        self.conn.refresh_display()
        return (
            f"Angle constraint '{cst.Name}': {args['angle']} deg between "
            f"'{args['component1']}' ({args['element1']}) and "
            f"'{args['component2']}' ({args['element2']}).{note}"
        )

    def _read_position(self, component: Any) -> list[float]:
        """Current 12-value position matrix of a component (see _POSITION_VBS)."""
        try:
            raw = self.conn.app.SystemService.Evaluate(
                _POSITION_VBS, 0, "catia_mcp_pos", [component]
            )
            matrix = [float(v) for v in raw]
            if len(matrix) == 12:
                return matrix
        except Exception:
            pass
        # Fallback: direct call (works on releases where pywin32 gets the array back)
        matrix = [0.0] * 12
        result = component.Position.GetComponents(matrix)
        if isinstance(result, (list, tuple)) and len(result) == 12:
            matrix = [float(v) for v in result]
        return matrix

    def _write_position(self, component: Any, matrix: list[float]) -> None:
        component.Position.SetComponents([float(v) for v in matrix])
        self.conn.refresh_display()

    def _move_component(self, args: dict[str, Any]) -> str:
        """Relative move: rotate about the component's own origin, then translate."""
        product = self.conn.get_active_product()
        component = product.Products.Item(args["component_name"])
        matrix = self._read_position(component)

        axes = matrix[:9]
        if not any(abs(v) > 1e-12 for v in axes):
            # Degenerate (all-zero) rotation, e.g. written by an earlier buggy
            # move: start again from the identity orientation.
            axes = list(_IDENTITY)

        rot = _rotation(args.get("rx", 0), args.get("ry", 0), args.get("rz", 0))
        new_axes: list[float] = []
        for j in range(3):  # each stored axis is a column vector of the orientation
            a = axes[3 * j:3 * j + 3]
            new_axes.extend(sum(rot[i][k] * a[k] for k in range(3)) for i in range(3))

        origin = [
            matrix[9] + args.get("tx", 0),
            matrix[10] + args.get("ty", 0),
            matrix[11] + args.get("tz", 0),
        ]
        self._write_position(component, new_axes + origin)
        return (
            f"Component '{args['component_name']}' moved: "
            f"T=({args.get('tx', 0)}, {args.get('ty', 0)}, {args.get('tz', 0)}) mm, "
            f"R=({args.get('rx', 0)}, {args.get('ry', 0)}, {args.get('rz', 0)}) deg. "
            f"{self._describe(self._read_position(component))}"
        )

    def _set_component_position(self, args: dict[str, Any]) -> str:
        """Absolute placement: orientation R = Rz * Ry * Rx, origin (x, y, z)."""
        product = self.conn.get_active_product()
        component = product.Products.Item(args["component_name"])
        rot = _rotation(args.get("rx", 0), args.get("ry", 0), args.get("rz", 0))
        axes = [rot[i][j] for j in range(3) for i in range(3)]  # column-wise
        origin = [args.get("x", 0), args.get("y", 0), args.get("z", 0)]
        self._write_position(component, axes + origin)
        return (
            f"Component '{args['component_name']}' placed. "
            f"{self._describe(self._read_position(component))}"
        )

    @staticmethod
    def _describe(matrix: list[float]) -> str:
        rx, ry, rz = _euler_deg(matrix)
        return (
            f"Now at ({matrix[9]:.3f}, {matrix[10]:.3f}, {matrix[11]:.3f}) mm, "
            f"rotation (rx={rx}, ry={ry}, rz={rz}) deg."
        )

    def _list_components(self) -> str:
        product = self.conn.get_active_product()
        products = product.Products

        components = []
        for i in range(1, products.Count + 1):
            comp = products.Item(i)
            try:
                matrix = self._read_position(comp)
            except Exception:
                matrix = [0.0] * 12
            degenerate = not any(abs(v) > 1e-12 for v in matrix[:9])
            rx, ry, rz = _euler_deg(matrix)
            entry = {
                "index": i,
                "name": comp.Name,
                "part_number": comp.PartNumber,
                "position": {
                    "x": round(matrix[9], 3),
                    "y": round(matrix[10], 3),
                    "z": round(matrix[11], 3),
                },
                "rotation_deg": {"rx": rx, "ry": ry, "rz": rz},
            }
            if degenerate:
                entry["warning"] = (
                    "Orientation matrix is all zeros (invalid); fix it with "
                    "catia_set_component_position."
                )
            components.append(entry)

        if not components:
            return "No components in the active assembly"
        return json.dumps(components, indent=2, ensure_ascii=False)

    def _list_constraints(self) -> str:
        product = self.conn.get_active_product()
        constraints = product.Connections("CATIAConstraints")

        cst_list = []
        for i in range(1, constraints.Count + 1):
            cst = constraints.Item(i)
            info = {
                "index": i,
                "name": cst.Name,
                "type": cst.Type if hasattr(cst, "Type") else "unknown",
            }
            try:
                info["status"] = "resolved" if cst.Status == 0 else "broken"
            except Exception:
                pass
            cst_list.append(info)

        if not cst_list:
            return "No constraints in the active assembly"
        return json.dumps(cst_list, indent=2, ensure_ascii=False)
