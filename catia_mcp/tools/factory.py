"""Factory / automation-cell tools for DELMIA V5 (and CATIA V5).

High-level tools for building automation layouts in one call each:

- search the installed DELMIA resource libraries (robots, weld guns,
  conveyors, equipment, facility, tooling, humans) and a user library;
- model simple equipment parts from primitives (boxes, cylinders) and save
  them to a library folder;
- apply a whole layout (insert + name + absolute placement) from a list;
- export the current layout as data;
- capture top and isometric views to image files for visual review.

DMU clash analysis is deliberately NOT exposed: iterating clearance
conflicts through COM crashes DELMIA V5-6R2022 for Student (B32).

Conventions: millimetres and degrees, Z up, the layout product's origin is
the floor origin, every component is placed by its own origin.
"""

from __future__ import annotations

import json
import math
import os
import time
from typing import Any

from catia_mcp.connection import CATIAConnection
from catia_mcp.tools.assembly import AssemblyTools, _euler_deg, _rotation

# ---------------------------------------------------------------------------
# Resource library index
# ---------------------------------------------------------------------------

# (category, path relative to the installation "startup" folder, extensions)
_LIBRARY_SOURCES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("robot", "Robotlib/V5DEVICES", (".catproduct",)),
    ("weldgun", "Weldgunlib", (".catproduct",)),
    ("human", "HumanCatalogs", (".catproduct",)),
    ("tooling", "Tooling", (".catpart", ".catproduct")),
    ("component", "components", (".catpart", ".catproduct")),
)

_CACHE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "catia-mcp")
_CACHE_FILE = os.path.join(_CACHE_DIR, "library_index.json")

# View directions for a Z-up factory floor: (sight, up)
_VIEWS = {
    "top": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    "iso": ((-1.0, -1.0, -1.0), (-1.0, -1.0, 2.0)),
    "front": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "side": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
}

# Sketch plane per primitive axis: origin plane attribute, and how a world
# point (x, y, z) maps to sketch (H, V) plus the offset along the normal.
# CATIA origin planes: XY (H=X, V=Y, N=+Z), YZ (H=Y, V=Z, N=+X), ZX (H=Z, V=X, N=+Y).
_AXIS_PLANES = {
    "z": ("PlaneXY", lambda p: (p[0], p[1]), lambda p: p[2]),
    "x": ("PlaneYZ", lambda p: (p[1], p[2]), lambda p: p[0]),
    "y": ("PlaneZX", lambda p: (p[2], p[0]), lambda p: p[1]),
}


class FactoryTools:
    """High-level layout and equipment tools."""

    def __init__(self, connection: CATIAConnection, assembly: AssemblyTools) -> None:
        self.conn = connection
        self.assembly = assembly
        self._index: list[dict[str, str]] | None = None

    # ------------------------------------------------------------------ schema
    def get_tool_definitions(self) -> list[dict[str, Any]]:
        placement = {
            "x": {"type": "number", "description": "Origin X (mm)", "default": 0},
            "y": {"type": "number", "description": "Origin Y (mm)", "default": 0},
            "z": {"type": "number", "description": "Origin Z (mm)", "default": 0},
            "rx": {"type": "number", "description": "Rotation about X (deg)", "default": 0},
            "ry": {"type": "number", "description": "Rotation about Y (deg)", "default": 0},
            "rz": {"type": "number", "description": "Rotation about Z / heading (deg)", "default": 0},
        }
        return [
            {
                "name": "delmia_search_library",
                "description": (
                    "Search the installed DELMIA resource libraries (robots from ABB, KUKA, "
                    "FANUC, ...; weld guns; conveyors; equipment; facility; tooling; humans) "
                    "and the user library for 3D files to insert into a layout. All words of "
                    "the query must appear in the file path (case-insensitive). Returns "
                    "category, name and absolute path, ready for delmia_apply_layout."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Words to match, e.g. 'kuka kr 10', 'abb irb 120', 'roller conveyor', 'fence'",
                        },
                        "category": {
                            "type": "string",
                            "enum": ["robot", "weldgun", "human", "tooling", "component", "user"],
                            "description": "Optional category filter",
                        },
                        "user_library_path": {
                            "type": "string",
                            "description": "Optional folder with the user's own CATPart/CATProduct files (default: env DELMIA_USER_LIBRARY)",
                        },
                        "limit": {"type": "integer", "default": 30},
                        "refresh": {"type": "boolean", "default": False, "description": "Rebuild the index"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "delmia_create_equipment_part",
                "description": (
                    "Model a simple equipment part (table, frame, guard, pedestal, bin, "
                    "conveyor body, machine envelope, ...) from primitives in ONE call, color "
                    "it and save it as a CATPart. Primitives: box {x, y: center; z: bottom; "
                    "dx, dy, dz: size} and cylinder {x, y, z: center of the start face; radius; "
                    "length; axis 'x'|'y'|'z' (extrudes along +axis)}. Each primitive may "
                    "carry 'color' [r,g,b] 0-255. The part's origin is the placement origin "
                    "later used by the layout, so put it on the floor (z=0) at a useful point."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Part number, e.g. 'Masa_Lucru_1200x800'"},
                        "file_path": {"type": "string", "description": "Where to save the .CATPart"},
                        "primitives": {
                            "type": "array",
                            "minItems": 1,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "type": {"type": "string", "enum": ["box", "cylinder"]},
                                    "x": {"type": "number", "default": 0},
                                    "y": {"type": "number", "default": 0},
                                    "z": {"type": "number", "default": 0},
                                    "dx": {"type": "number"},
                                    "dy": {"type": "number"},
                                    "dz": {"type": "number"},
                                    "radius": {"type": "number"},
                                    "length": {"type": "number"},
                                    "axis": {"type": "string", "enum": ["x", "y", "z"], "default": "z"},
                                    "color": {"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 3},
                                },
                                "required": ["type"],
                            },
                        },
                        "color": {
                            "type": "array",
                            "items": {"type": "integer"},
                            "minItems": 3,
                            "maxItems": 3,
                            "description": "Default color [r,g,b] for the whole part",
                        },
                        "close_after_save": {"type": "boolean", "default": True},
                    },
                    "required": ["name", "file_path", "primitives"],
                },
            },
            {
                "name": "delmia_apply_layout",
                "description": (
                    "Apply a whole layout to the ACTIVE product in one call. For each item: "
                    "if a top-level component with that instance name exists it is re-placed; "
                    "otherwise 'file' is inserted and renamed to 'name'. Placement is absolute "
                    "(x, y, z mm; rx, ry, rz deg, R = Rz*Ry*Rx). Optionally saves the product."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "items": {
                            "type": "array",
                            "minItems": 1,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string", "description": "Unique instance name, e.g. 'R1_KUKA'"},
                                    "file": {"type": "string", "description": "CATPart/CATProduct to insert when the instance does not exist"},
                                    **placement,
                                },
                                "required": ["name"],
                            },
                        },
                        "remove_unlisted": {
                            "type": "boolean",
                            "default": False,
                            "description": "Delete top-level components whose names are not in items",
                        },
                        "save_path": {"type": "string", "description": "Optional .CATProduct path to save the layout to"},
                    },
                    "required": ["items"],
                },
            },
            {
                "name": "delmia_export_layout",
                "description": (
                    "Export the active product's top-level components as layout data "
                    "(name, part number, source file, x/y/z, rx/ry/rz), the same shape "
                    "delmia_apply_layout accepts. Optionally writes it to a JSON file."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string", "description": "Optional .json output path"},
                    },
                },
            },
            {
                "name": "delmia_capture_views",
                "description": (
                    "Capture the active 3D window from standard Z-up views (top, iso, front, "
                    "side), fitted to all geometry, as JPG files for visual review. Read the "
                    "returned image files to check the layout."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "directory": {"type": "string", "description": "Output folder"},
                        "prefix": {"type": "string", "default": "layout"},
                        "views": {
                            "type": "array",
                            "items": {"type": "string", "enum": list(_VIEWS)},
                            "default": ["top", "iso"],
                        },
                    },
                    "required": ["directory"],
                },
            },
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> str:
        match tool_name:
            case "delmia_search_library":
                return self._search_library(arguments)
            case "delmia_create_equipment_part":
                return self._create_equipment_part(arguments)
            case "delmia_apply_layout":
                return self._apply_layout(arguments)
            case "delmia_export_layout":
                return self._export_layout(arguments)
            case "delmia_capture_views":
                return self._capture_views(arguments)
            case _:
                raise ValueError(f"Unknown factory tool: {tool_name}")

    # --------------------------------------------------------------- library
    def _startup_dir(self) -> str:
        override = os.environ.get("DELMIA_STARTUP_DIR")
        if override:
            return override
        exe = self.conn.app.FullName  # ...\B32\win_b64\code\bin\DELMIA.exe
        return os.path.normpath(os.path.join(os.path.dirname(exe), "..", "..", "startup"))

    def _build_index(self, startup: str) -> list[dict[str, str]]:
        entries: list[dict[str, str]] = []
        for category, rel, exts in _LIBRARY_SOURCES:
            root = os.path.join(startup, rel)
            for dirpath, _dirs, files in os.walk(root):
                for fname in files:
                    if os.path.splitext(fname)[1].lower() not in exts:
                        continue
                    full = os.path.join(dirpath, fname)
                    relpath = os.path.relpath(full, root)
                    parts = relpath.split(os.sep)
                    group = parts[0] if len(parts) > 1 else ""
                    entries.append({
                        "category": category,
                        "group": group,  # vendor for robots, sub-library for components
                        "name": os.path.splitext(fname)[0],
                        "path": full,
                    })
        return entries

    def _library(self, refresh: bool) -> list[dict[str, str]]:
        if self._index is not None and not refresh:
            return self._index
        startup = self._startup_dir()
        if not refresh and os.path.exists(_CACHE_FILE):
            try:
                with open(_CACHE_FILE, encoding="utf-8") as fh:
                    cached = json.load(fh)
                if cached.get("startup") == startup:
                    self._index = cached["entries"]
                    return self._index
            except Exception:
                pass
        self._index = self._build_index(startup)
        os.makedirs(_CACHE_DIR, exist_ok=True)
        with open(_CACHE_FILE, "w", encoding="utf-8") as fh:
            json.dump({"startup": startup, "built": time.time(), "entries": self._index}, fh)
        return self._index

    def _search_library(self, args: dict[str, Any]) -> str:
        tokens = [t for t in args["query"].lower().replace("_", " ").split() if t]
        category = args.get("category")
        limit = int(args.get("limit", 30))
        entries = list(self._library(bool(args.get("refresh"))))

        user_dir = args.get("user_library_path") or os.environ.get("DELMIA_USER_LIBRARY")
        if user_dir and os.path.isdir(user_dir):
            for dirpath, _dirs, files in os.walk(user_dir):
                for fname in files:
                    if os.path.splitext(fname)[1].lower() in (".catpart", ".catproduct"):
                        entries.append({
                            "category": "user",
                            "group": os.path.relpath(dirpath, user_dir),
                            "name": os.path.splitext(fname)[0],
                            "path": os.path.join(dirpath, fname),
                        })

        def haystack(e: dict[str, str]) -> str:
            return (e["category"] + " " + e["path"]).lower().replace("_", " ")

        hits = [
            e for e in entries
            if (not category or e["category"] == category)
            and all(t in haystack(e) for t in tokens)
        ]
        def rank(e: dict[str, str]) -> tuple[int, int, int, int, str]:
            name = e["name"].lower().replace("_", "").replace("-", "").replace(" ", "")
            joined = [a + b for a, b in zip(tokens, tokens[1:])]  # "kr" + "10" -> "kr10"
            # best: name starts with a joined pair, then contains one, then tokens in name
            starts = any(name.startswith(j) and not name[len(j):len(j) + 1].isdigit() for j in joined)
            contains = sum(j in name for j in joined)
            in_name = sum(t in name for t in tokens)
            return (-int(starts), -contains, -in_name, len(name), e["name"])

        hits.sort(key=rank)
        return json.dumps(
            {"total_matches": len(hits), "shown": min(limit, len(hits)), "results": hits[:limit]},
            indent=1,
            ensure_ascii=False,
        )

    # -------------------------------------------------------------- modeling
    def _create_equipment_part(self, args: dict[str, Any]) -> str:
        app = self.conn.app
        doc = app.Documents.Add("Part")
        part = doc.Part
        name = args["name"]
        try:
            doc.Product.PartNumber = name
        except Exception:
            pass
        body = part.MainBody
        hsf = part.HybridShapeFactory
        sf = part.ShapeFactory
        origin = part.OriginElements
        construction = part.HybridBodies.Add()
        construction.Name = "Constructie"

        features: list[tuple[Any, list[int] | None]] = []
        for index, prim in enumerate(args["primitives"], start=1):
            kind = prim["type"]
            axis = prim.get("axis", "z") if kind == "cylinder" else "z"
            plane_attr, to_hv, to_offset = _AXIS_PLANES[axis]
            point = (prim.get("x", 0.0), prim.get("y", 0.0), prim.get("z", 0.0))
            base_plane = getattr(origin, plane_attr)
            offset = to_offset(point)
            if abs(offset) > 1e-9:
                plane = hsf.AddNewPlaneOffset(part.CreateReferenceFromObject(base_plane), offset, False)
                construction.AppendHybridShape(plane)
                part.UpdateObject(plane)
                support = plane
            else:
                support = base_plane
            sketch = body.Sketches.Add(part.CreateReferenceFromObject(support))
            f2d = sketch.OpenEdition()
            h, v = to_hv(point)
            if kind == "box":
                dx, dy, height = prim["dx"], prim["dy"], prim["dz"]
                x1, y1, x2, y2 = h - dx / 2, v - dy / 2, h + dx / 2, v + dy / 2
                f2d.CreateLine(x1, y1, x2, y1)
                f2d.CreateLine(x2, y1, x2, y2)
                f2d.CreateLine(x2, y2, x1, y2)
                f2d.CreateLine(x1, y2, x1, y1)
            elif kind == "cylinder":
                f2d.CreateClosedCircle(h, v, prim["radius"])
                height = prim["length"]
            else:
                raise ValueError(f"Unknown primitive type '{kind}'")
            sketch.CloseEdition()
            sketch.Name = f"Schita_{index}_{kind}"
            part.InWorkObject = body
            pad = sf.AddNewPad(sketch, height)
            pad.Name = f"{kind.capitalize()}_{index}"
            part.UpdateObject(pad)
            features.append((pad, prim.get("color")))

        try:
            construction_vis = doc.Selection
            construction_vis.Clear()
            construction_vis.Add(construction)
            construction_vis.VisProperties.SetShow(1)  # catVisPropertyNoShowAttr
            construction_vis.Clear()
        except Exception:
            pass
        part.Update()

        color_notes = self._apply_colors(doc, body, args.get("color"), features)

        file_path = os.path.normpath(os.path.abspath(args["file_path"]))
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        previous = app.DisplayFileAlerts
        app.DisplayFileAlerts = False
        try:
            doc.SaveAs(file_path)
        finally:
            app.DisplayFileAlerts = previous
        if args.get("close_after_save", True):
            doc.Close()
        return (
            f"Equipment part '{name}' created with {len(features)} primitive(s) and saved to "
            f"{file_path}.{color_notes}"
        )

    @staticmethod
    def _apply_colors(doc: Any, body: Any, default: list[int] | None,
                      features: list[tuple[Any, list[int] | None]]) -> str:
        sel = doc.Selection
        notes = ""
        try:
            if default:
                sel.Clear()
                sel.Add(body)
                sel.VisProperties.SetRealColor(int(default[0]), int(default[1]), int(default[2]), 1)
            for feature, color in features:
                if color:
                    sel.Clear()
                    sel.Add(feature)
                    sel.VisProperties.SetRealColor(int(color[0]), int(color[1]), int(color[2]), 1)
        except Exception as exc:  # colors are cosmetic: never fail the build on them
            notes = f" (color not applied: {exc})"
        finally:
            sel.Clear()
        return notes

    # ---------------------------------------------------------------- layout
    @staticmethod
    def _find_child(products: Any, name: str) -> Any | None:
        for i in range(1, products.Count + 1):
            child = products.Item(i)
            if child.Name == name:
                return child
        return None

    def _apply_layout(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        report: list[str] = []
        wanted = set()
        for item in args["items"]:
            name = item["name"]
            wanted.add(name)
            comp = self._find_child(products, name)
            action = "placed"
            if comp is None:
                file = item.get("file")
                if not file:
                    report.append(f"SKIPPED {name}: not in the product and no 'file' given")
                    continue
                file = os.path.normpath(os.path.abspath(file))
                if not os.path.exists(file):
                    report.append(f"SKIPPED {name}: file not found {file}")
                    continue
                before = products.Count
                products.AddComponentsFromFiles([file], "All")
                if products.Count == before:
                    report.append(f"FAILED {name}: CATIA did not insert {file}")
                    continue
                comp = products.Item(products.Count)
                try:
                    comp.Name = name
                except Exception as exc:
                    report.append(f"WARNING {name}: kept instance name '{comp.Name}' ({exc})")
                action = "inserted"
            rot = _rotation(item.get("rx", 0), item.get("ry", 0), item.get("rz", 0))
            axes = [rot[i][j] for j in range(3) for i in range(3)]
            comp.Position.SetComponents(
                [float(v) for v in axes + [item.get("x", 0), item.get("y", 0), item.get("z", 0)]]
            )
            report.append(
                f"{action} {comp.Name} at ({item.get('x', 0)}, {item.get('y', 0)}, "
                f"{item.get('z', 0)}) rz={item.get('rz', 0)}"
            )

        if args.get("remove_unlisted"):
            sel = self.conn.active_document.Selection
            for i in range(products.Count, 0, -1):
                child = products.Item(i)
                child_name = child.Name
                if child_name not in wanted:
                    sel.Clear()
                    sel.Add(child)
                    sel.Delete()
                    report.append(f"removed {child_name}")
            sel.Clear()

        try:
            product.Update()
        except Exception:
            pass
        self.conn.refresh_display()

        save_path = args.get("save_path")
        if save_path:
            report.append(self._save_active(save_path))
        return "\n".join(report)

    def _save_active(self, path: str) -> str:
        app = self.conn.app
        doc = self.conn.active_document
        path = os.path.normpath(os.path.abspath(path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        previous = app.DisplayFileAlerts
        app.DisplayFileAlerts = False
        try:
            doc.SaveAs(path)
        finally:
            app.DisplayFileAlerts = previous
        return f"saved layout to {path}"

    def _export_layout(self, args: dict[str, Any]) -> str:
        product = self.conn.get_active_product()
        products = product.Products
        items = []
        for i in range(1, products.Count + 1):
            comp = products.Item(i)
            matrix = self.assembly._read_position(comp)
            rx, ry, rz = _euler_deg(matrix)
            try:
                source = comp.ReferenceProduct.Parent.FullName
            except Exception:
                source = None
            items.append({
                "name": comp.Name,
                "part_number": comp.PartNumber,
                "file": source,
                "x": round(matrix[9], 3),
                "y": round(matrix[10], 3),
                "z": round(matrix[11], 3),
                "rx": rx,
                "ry": ry,
                "rz": rz,
            })
        data = {"product": product.PartNumber, "units": "mm/deg", "items": items}
        text = json.dumps(data, indent=2, ensure_ascii=False)
        path = args.get("file_path")
        if path:
            path = os.path.normpath(os.path.abspath(path))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return f"Layout with {len(items)} component(s) written to {path}\n{text}"
        return text

    # ----------------------------------------------------------------- views
    def _capture_views(self, args: dict[str, Any]) -> str:
        directory = os.path.normpath(os.path.abspath(args["directory"]))
        os.makedirs(directory, exist_ok=True)
        prefix = args.get("prefix", "layout")
        viewer = self.conn.app.ActiveWindow.ActiveViewer
        viewpoint = viewer.Viewpoint3D
        files = []
        for view in args.get("views") or ["top", "iso"]:
            sight, up = _VIEWS[view]
            norm_s = math.sqrt(sum(c * c for c in sight))
            norm_u = math.sqrt(sum(c * c for c in up))
            viewpoint.PutSightDirection([c / norm_s for c in sight])
            viewpoint.PutUpDirection([c / norm_u for c in up])
            viewer.Reframe()
            viewer.Update()
            path = os.path.join(directory, f"{prefix}_{view}.jpg")
            viewer.CaptureToFile(5, path)  # catCaptureFormatJPEG
            files.append(path)
        return "Captured:\n" + "\n".join(files)
