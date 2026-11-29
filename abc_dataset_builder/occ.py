"""Lazy OpenCascade bridge.

Keeping all OCC imports in this module lets dependency-light commands and
tests run without loading the large native runtime.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import numpy as np

from .geometry import TYPE_IDS
from .util import canonical_direction, unit


_STEP_TARGET_METERS_CONFIGURED = False


def require_occ() -> None:
    try:
        import OCC.Core  # noqa: F401
    except ImportError as error:
        raise RuntimeError(
            "OpenCascade Python bindings are required. Create the dedicated "
            "environment with: conda env create -f environment-abc.yml"
        ) from error


def _set_step_target_unit_meters() -> None:
    """Tell STEP transfer that one resulting coordinate unit is one metre."""
    global _STEP_TARGET_METERS_CONFIGURED
    if _STEP_TARGET_METERS_CONFIGURED:
        return
    try:
        from OCC.Core.Interface import Interface_Static

        for method_name in ("SetCVal_s", "SetCVal"):
            method = getattr(Interface_Static, method_name, None)
            if method:
                result = method("xstep.cascade.unit", "M")
                if result is not False:
                    _STEP_TARGET_METERS_CONFIGURED = True
                    return
    except (ImportError, TypeError, AttributeError):
        pass
    try:
        from OCC.Core.Interface import Interface_Static_SetCVal

        result = Interface_Static_SetCVal("xstep.cascade.unit", "M")
        if result is not False:
            _STEP_TARGET_METERS_CONFIGURED = True
            return
    except (ImportError, TypeError, AttributeError):
        pass
    raise RuntimeError(
        "this pythonocc build cannot set xstep.cascade.unit=M; refusing to guess STEP units"
    )


def read_step_solids(path: str | Path) -> list:
    require_occ()
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    reader = STEPControl_Reader()
    # STEPControl registers its Interface_Static parameters lazily when the
    # first reader is constructed.  In pythonocc-core 7.7, attempting to set
    # xstep.cascade.unit before this point simply returns False.
    _set_step_target_unit_meters()
    status = reader.ReadFile(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"OpenCascade failed to read STEP file: {path}")
    if reader.TransferRoots() <= 0:
        raise RuntimeError(f"STEP file has no transferable roots: {path}")
    shape = reader.OneShape()
    solids = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids.append(explorer.Current())
        explorer.Next()
    return solids


def iter_faces(shape) -> Iterator:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    try:
        from OCC.Core.TopoDS import topods

        cast_face = topods.Face
    except (ImportError, AttributeError):
        from OCC.Core.TopoDS import topods_Face

        cast_face = topods_Face
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        yield cast_face(explorer.Current())
        explorer.Next()


def _xyz(value) -> list[float]:
    return [float(value.X()), float(value.Y()), float(value.Z())]


def _surface_properties(face) -> tuple[float, list[float]]:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return float(props.Mass()), _xyz(props.CentreOfMass())


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _bbox(shape) -> tuple[list[float], list[float]]:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    box.SetGap(0.0)
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return [float(xmin), float(ymin), float(zmin)], [float(xmax), float(ymax), float(zmax)]


def face_primitive(face, face_id: int) -> dict:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere
    from OCC.Core.TopAbs import TopAbs_REVERSED

    adaptor = BRepAdaptor_Surface(face, True)
    surface_type = adaptor.GetType()
    area, centroid = _surface_properties(face)
    reversed_face = bool(face.Orientation() == TopAbs_REVERSED)
    primitive = {
        "cad_face_id": int(face_id),
        "area_m2": area,
        "centroid": centroid,
        "face_orientation": "reversed" if reversed_face else "forward",
    }
    if surface_type == GeomAbs_Plane:
        plane = adaptor.Plane()
        normal = np.asarray(_xyz(plane.Axis().Direction()), dtype=np.float64)
        if reversed_face:
            normal = -normal
        primitive.update(
            type="plane",
            type_id=TYPE_IDS["plane"],
            point=_xyz(plane.Location()),
            normal=unit(normal).tolist(),
        )
    elif surface_type == GeomAbs_Sphere:
        sphere = adaptor.Sphere()
        primitive.update(
            type="sphere",
            type_id=TYPE_IDS["sphere"],
            center=_xyz(sphere.Location()),
            radius=float(sphere.Radius()),
            normal_sign=-1 if reversed_face else 1,
        )
    elif surface_type == GeomAbs_Cylinder:
        cylinder = adaptor.Cylinder()
        primitive.update(
            type="cylinder",
            type_id=TYPE_IDS["cylinder"],
            axis_point=_xyz(cylinder.Location()),
            axis_direction=canonical_direction(_xyz(cylinder.Axis().Direction())).tolist(),
            radius=float(cylinder.Radius()),
            normal_sign=-1 if reversed_face else 1,
            is_hole_candidate=reversed_face,
        )
    else:
        primitive.update(type="other", type_id=TYPE_IDS["other"])
    return primitive


def inspect_solid(shape, solid_index: int) -> dict:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    bbox_min, bbox_max = _bbox(shape)
    extents = np.asarray(bbox_max) - np.asarray(bbox_min)
    faces = [face_primitive(face, index) for index, face in enumerate(iter_faces(shape), 1)]
    total_area = float(sum(face["area_m2"] for face in faces))
    regular_area = float(
        sum(face["area_m2"] for face in faces if face["type"] in {"plane", "sphere", "cylinder"})
    )
    counts = {
        kind: sum(face["type"] == kind for face in faces)
        for kind in ("plane", "sphere", "cylinder", "other")
    }
    small_faces = sum(
        face["area_m2"] <= 0.01 * total_area for face in faces
    ) if total_area > 0 else 0
    plane_levels = []
    for face in faces:
        if face["type"] != "plane":
            continue
        normal = canonical_direction(face["normal"])
        offset = float(normal @ np.asarray(face["point"], dtype=np.float64))
        matched = False
        for level in plane_levels:
            if abs(float(normal @ level["normal"])) > 0.999:
                level["offsets"].append(offset)
                matched = True
                break
        if not matched:
            plane_levels.append({"normal": normal, "offsets": [offset]})
    distinct_parallel_levels = max(
        (len({round(value, 8) for value in group["offsets"]}) for group in plane_levels), default=0
    )
    return {
        "solid_index": int(solid_index),
        "valid_brep": valid,
        "face_count": len(faces),
        "surface_counts": counts,
        "total_area_m2": total_area,
        "regular_area_fraction": regular_area / total_area if total_area > 0 else 0.0,
        "volume_m3": _volume(shape),
        "bbox_min_m": bbox_min,
        "bbox_max_m": bbox_max,
        "dimensions_m": extents.tolist(),
        "diagonal_m": float(np.linalg.norm(extents)),
        "small_face_count": int(small_faces),
        "cylinder_hole_candidates": sum(
            face.get("is_hole_candidate", False) for face in faces
        ),
        "cylinder_boss_candidates": sum(
            face["type"] == "cylinder" and not face.get("is_hole_candidate", False) for face in faces
        ),
        "parallel_plane_level_count": int(distinct_parallel_levels),
        "has_step_candidate": bool(distinct_parallel_levels >= 3),
        "faces": faces,
    }


def triangulate_solid(shape, linear_deflection: float, angular_deflection: float,
                      *, max_triangles: int = 0, max_vertices: int = 0) -> dict:
    """Triangulate each Face and return one mesh with stable triangle labels."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.TopLoc import TopLoc_Location

    vertices: list[list[float]] = []
    triangles: list[list[int]] = []
    triangle_faces: list[int] = []
    # IncrementalMesh otherwise may reuse a coarser triangulation left by a
    # previous adaptive attempt on the same TopoDS_Shape.
    breptools.Clean(shape)
    mesher = BRepMesh_IncrementalMesh(
        shape, float(linear_deflection), False, float(angular_deflection), True
    )
    mesher.Perform()
    if not mesher.IsDone():
        raise RuntimeError("OpenCascade meshing failed for solid")
    for face_id, face in enumerate(iter_faces(shape), 1):
        location = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation(face, location)
        if triangulation is None or (hasattr(triangulation, "IsNull") and triangulation.IsNull()):
            continue
        node_count = triangulation.NbNodes()
        triangle_count = triangulation.NbTriangles()
        if max_triangles > 0 and len(triangles) + triangle_count > max_triangles:
            raise RuntimeError(f"mesh_triangle_budget_exceeded: {len(triangles) + triangle_count} > {max_triangles}")
        if max_vertices > 0 and len(vertices) + node_count > max_vertices:
            raise RuntimeError(f"mesh_vertex_budget_exceeded: {len(vertices) + node_count} > {max_vertices}")
        transform = location.Transformation()
        offset = len(vertices)
        for node_index in range(1, node_count + 1):
            point = triangulation.Node(node_index).Transformed(transform)
            vertices.append(_xyz(point))
        reversed_face = face.Orientation() == TopAbs_REVERSED
        for triangle_index in range(1, triangle_count + 1):
            n1, n2, n3 = triangulation.Triangle(triangle_index).Get()
            indices = [offset + n1 - 1, offset + n2 - 1, offset + n3 - 1]
            if reversed_face:
                indices[1], indices[2] = indices[2], indices[1]
            triangles.append(indices)
            triangle_faces.append(face_id)
    if not triangles:
        raise RuntimeError("solid produced no triangles")
    return {
        # Preserve OCC coordinates in float64 through analytic mesh-quality
        # checks and model transforms.  ABC parts may be authored far from the
        # CAD origin, where an early float32 cast loses micrometre precision.
        "vertices": np.asarray(vertices, dtype=np.float64),
        "triangles": np.asarray(triangles, dtype=np.int32),
        "triangle_faces": np.asarray(triangle_faces, dtype=np.uint32),
    }


def transformed_shape(shape, matrix):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf

    value = np.asarray(matrix, dtype=np.float64)
    transform = gp_Trsf()
    transform.SetValues(
        float(value[0, 0]), float(value[0, 1]), float(value[0, 2]), float(value[0, 3]),
        float(value[1, 0]), float(value[1, 1]), float(value[1, 2]), float(value[1, 3]),
        float(value[2, 0]), float(value[2, 1]), float(value[2, 2]), float(value[2, 3]),
    )
    operation = BRepBuilderAPI_Transform(shape, transform, True)
    if not operation.IsDone():
        raise RuntimeError("OpenCascade failed to transform a scene object")
    return operation.Shape()


def intersection_volume(shape_a, shape_b) -> float:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

    operation = BRepAlgoAPI_Common(shape_a, shape_b)
    operation.Build()
    if not operation.IsDone():
        raise RuntimeError("OpenCascade boolean intersection failed")
    common = operation.Shape()
    return max(0.0, _volume(common))
