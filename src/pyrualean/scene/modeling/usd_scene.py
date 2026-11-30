"""Build a metric USD scene with independently movable, hollow drawers."""

from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade


class SceneBuilder:
    def __init__(self, output_path: str | Path):
        self.output_path = Path(output_path).resolve()
        if self.output_path.exists():
            raise FileExistsError(self.output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.stage = Usd.Stage.CreateNew(str(self.output_path))
        UsdGeom.SetStageMetersPerUnit(self.stage, 1.0)
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        self.stage.SetDefaultPrim(UsdGeom.Xform.Define(self.stage, "/Scene").GetPrim())
        self.material = UsdShade.Material.Define(self.stage, "/Scene/ContactMaterial")
        contact = UsdPhysics.MaterialAPI.Apply(self.material.GetPrim())
        contact.CreateStaticFrictionAttr(0.65)
        contact.CreateDynamicFrictionAttr(0.5)
        contact.CreateRestitutionAttr(0.0)

    def box(self, path: str, size: list, position: list, color: list) -> None:
        half = np.asarray(size, dtype=float) / 2
        points = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
                  (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
        mesh = UsdGeom.Mesh.Define(self.stage, path)
        mesh.CreatePointsAttr([Gf.Vec3f(*(np.asarray(point) * half)) for point in points])
        mesh.CreateFaceVertexCountsAttr([4] * 6)
        mesh.CreateFaceVertexIndicesAttr([
            0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4,
            1, 2, 6, 5, 2, 3, 7, 6, 3, 0, 4, 7,
        ])
        mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        mesh.CreateExtentAttr([Gf.Vec3f(*(-half)), Gf.Vec3f(*half)])
        mesh.CreateDisplayColorAttr([Gf.Vec3f(*color)])
        mesh.AddTranslateOp().Set(Gf.Vec3d(*position))
        UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
        UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr("convexHull")
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(
            self.material, UsdShade.Tokens.weakerThanDescendants, "physics"
        )

    def geometry(self, path: str, geometry: dict, position: list, color: list):
        """Author one collision shape; cylinder dimensions are radius/length in metres."""
        kind = geometry["type"]
        if kind == "box":
            self.box(path, geometry["size"], position, color)
            return self.stage.GetPrimAtPath(path)
        if kind == "cylinder":
            shape = UsdGeom.Cylinder.Define(self.stage, path)
            radius, length = geometry["radius"], geometry["length"]
            axis = geometry["axis"]
            shape.CreateRadiusAttr(radius)
            shape.CreateHeightAttr(length)
            shape.CreateAxisAttr(axis)
            half = np.full(3, radius)
            half["XYZ".index(axis)] = length / 2
            shape.CreateExtentAttr([Gf.Vec3f(*(-half)), Gf.Vec3f(*half)])
        elif kind == "convex_mesh":
            shape = UsdGeom.Mesh.Define(self.stage, path)
            points = np.asarray(geometry["vertices"], dtype=float)
            faces = geometry["faces"]
            shape.CreatePointsAttr([Gf.Vec3f(*point) for point in points])
            shape.CreateFaceVertexCountsAttr([len(face) for face in faces])
            shape.CreateFaceVertexIndicesAttr([index for face in faces for index in face])
            shape.CreateExtentAttr([Gf.Vec3f(*points.min(0)), Gf.Vec3f(*points.max(0))])
            shape.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
            UsdPhysics.MeshCollisionAPI.Apply(shape.GetPrim()).CreateApproximationAttr("convexHull")
        else:
            raise ValueError(f"Unsupported collision geometry: {kind}")
        shape.CreateDisplayColorAttr([Gf.Vec3f(*color)])
        shape.AddTranslateOp().Set(Gf.Vec3d(*position))
        prim = shape.GetPrim()
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(
            self.material, UsdShade.Tokens.weakerThanDescendants, "physics"
        )
        return prim

    def prop(self, prop: dict) -> None:
        """Preserve authored shape priors rather than replacing every prop by a box."""
        shape = prop.get("shape", {"type": "box", "size": prop["size"]})
        kind = shape["type"]
        if kind == "cylinder":
            geometry = {"type": kind, "radius": shape["radius_m"],
                        "length": shape["length_m"], "axis": shape["axis"]}
        elif kind == "regular_prism":
            angles = np.deg2rad(shape["cross_section_start_angle_deg"]
                               + 360 * np.arange(shape["sides"]) / shape["sides"])
            cross = shape["circumradius_m"] * np.c_[np.cos(angles), np.sin(angles)]
            count = len(cross)
            points = np.concatenate([np.c_[np.full(count, x), cross]
                                     for x in (-shape["length_m"] / 2, shape["length_m"] / 2)])
            points = np.roll(points, "XYZ".index(shape["axis"]), axis=1)
            faces = [list(range(count - 1, -1, -1)), list(range(count, 2 * count))]
            faces += [[k, (k + 1) % count, count + (k + 1) % count, count + k]
                      for k in range(count)]
            geometry = {"type": "convex_mesh", "vertices": points.tolist(), "faces": faces}
        else:
            geometry = shape
        prim = self.geometry("/Scene/" + prop["name"], geometry, prop["position"], prop["color"])
        UsdGeom.Xformable(prim).AddRotateZOp().Set(float(np.rad2deg(prop.get("orientation_z_rad", 0))))
        if prop.get("dynamic", False):
            UsdPhysics.RigidBodyAPI.Apply(prim)
            UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(prop["mass_prior_kg"])

    def cabinet(self, cabinet: dict) -> list[dict]:
        root = UsdGeom.Xform.Define(self.stage, "/Scene/Cabinet")
        root.AddTranslateOp().Set(Gf.Vec3d(*cabinet["position"]))
        yaw = cabinet.get("orientation_z_rad", 0.0)
        root.AddRotateZOp().Set(float(np.rad2deg(yaw)))
        UsdPhysics.ArticulationRootAPI.Apply(root.GetPrim())
        base_path = "/Scene/Cabinet/Base"
        base = UsdGeom.Xform.Define(self.stage, base_path)
        UsdPhysics.RigidBodyAPI.Apply(base.GetPrim())
        UsdPhysics.MassAPI.Apply(base.GetPrim()).CreateMassAttr(5.0)
        fixed = UsdPhysics.FixedJoint.Define(self.stage, "/Scene/Cabinet/WorldFixed")
        fixed.CreateBody1Rel().SetTargets([Sdf.Path(base_path)])
        fixed.CreateLocalPos0Attr(Gf.Vec3f(*cabinet["position"]))
        fixed.CreateLocalPos1Attr(Gf.Vec3f(0.0))
        fixed.CreateLocalRot0Attr(Gf.Quatf(float(np.cos(yaw / 2)),
                                         Gf.Vec3f(0, 0, float(np.sin(yaw / 2)))))
        fixed.CreateLocalRot1Attr(Gf.Quatf(1.0))

        depth, width, height = cabinet["size"]
        wall = cabinet["wall_thickness"]
        color = [0.82, 0.80, 0.72]
        parts = [
            ("Bottom", [depth, width, wall], [0, 0, wall / 2]),
            ("Top", [depth, width, wall], [0, 0, height - wall / 2]),
            ("Back", [wall, width, height - 2 * wall], [-depth / 2 + wall / 2, 0, height / 2]),
            ("Left", [depth - wall, wall, height - 2 * wall],
             [wall / 2, width / 2 - wall / 2, height / 2]),
            ("Right", [depth - wall, wall, height - 2 * wall],
             [wall / 2, -width / 2 + wall / 2, height / 2]),
        ]
        for name, size, position in parts:
            self.box(f"{base_path}/{name}", size, position, color)
        return [self.drawer(cabinet, drawer) for drawer in cabinet["drawers"]]

    def drawer(self, cabinet: dict, drawer: dict) -> dict:
        depth, width, _ = cabinet["size"]
        wall = cabinet["wall_thickness"]
        clearance = 0.002
        z_min = max(drawer["z_min"], wall) + clearance
        z_max = min(drawer["z_max"], cabinet["size"][2] - wall) - clearance
        height = z_max - z_min
        inner_width = width - 2 * wall - 2 * clearance
        inner_depth = depth - wall - 2 * clearance
        center_x = wall / 2
        mid_z = (z_min + z_max) / 2
        path = f'/Scene/Cabinet/{drawer["name"]}'
        link = UsdGeom.Xform.Define(self.stage, path)
        UsdPhysics.RigidBodyAPI.Apply(link.GetPrim())
        UsdPhysics.MassAPI.Apply(link.GetPrim()).CreateMassAttr(0.4)
        color = [0.88, 0.87, 0.81]
        parts = [
            ("Bottom", [inner_depth, inner_width, wall], [center_x, 0, z_min + wall / 2]),
            ("Back", [wall, inner_width, height - wall],
             [-depth / 2 + 1.5 * wall + clearance, 0, mid_z + wall / 2]),
            ("Left", [inner_depth - wall, wall, height - wall],
             [wall, (inner_width - wall) / 2, mid_z + wall / 2]),
            ("Right", [inner_depth - wall, wall, height - wall],
             [wall, -(inner_width - wall) / 2, mid_z + wall / 2]),
            ("Front", [wall, width - 2 * clearance, height],
             [depth / 2 + wall / 2, 0, mid_z]),
        ]
        for name, size, position in parts:
            self.box(f"{path}/{name}", size, position, color)
        radius, handle_width = drawer["handle"]["radius"], drawer["handle"]["width"]
        handle_size = drawer["handle"].get("size_m", [2 * radius, handle_width, 2 * radius])
        handle_geometry = drawer["handle"].get("geometry", {"type": "box", "size": handle_size})
        self.geometry(f"{path}/Handle", handle_geometry,
                      [depth / 2 + wall + 3 * radius, 0, mid_z], [0.08, 0.08, 0.08])
        for index, sign in enumerate((-1, 1)):
            self.box(f"{path}/HandlePost{index}", [2 * radius, 2 * radius, 2 * radius],
                     [depth / 2 + wall + radius, sign * (handle_width / 2 - radius), mid_z],
                     [0.08, 0.08, 0.08])

        joint_path = f'/Scene/Cabinet/{drawer["name"]}_joint'
        joint = UsdPhysics.PrismaticJoint.Define(self.stage, joint_path)
        joint.CreateBody0Rel().SetTargets([Sdf.Path("/Scene/Cabinet/Base")])
        joint.CreateBody1Rel().SetTargets([Sdf.Path(path)])
        joint.CreateAxisAttr(UsdPhysics.Tokens.x)
        joint.CreateLowerLimitAttr(0.0)
        joint.CreateUpperLimitAttr(drawer["travel"])
        joint.CreateCollisionEnabledAttr(False)
        drive = UsdPhysics.DriveAPI.Apply(joint.GetPrim(), "linear")
        drive.CreateTypeAttr("force")
        drive.CreateStiffnessAttr(0.0)
        drive.CreateDampingAttr(1.0)
        drive.CreateMaxForceAttr(2.0)
        return {"name": f'{drawer["name"]}_joint', "path": joint_path,
                "body": path, "axis": "X", "limits_m": [0.0, drawer["travel"]]}

    def camera(self, camera: dict) -> None:
        intrinsics = np.asarray(camera["intrinsics"])
        width, height = camera["image_size"]
        focal = 20.955 * intrinsics[0, 0] / width
        usd_camera = UsdGeom.Camera.Define(self.stage, "/Scene/Camera")
        usd_camera.CreateFocalLengthAttr(float(focal))
        usd_camera.CreateHorizontalApertureAttr(20.955)
        usd_camera.CreateVerticalApertureAttr(float(focal * height / intrinsics[1, 1]))
        usd_camera.CreateHorizontalApertureOffsetAttr(
            float((width / 2 - intrinsics[0, 2]) * focal / intrinsics[0, 0])
        )
        usd_camera.CreateVerticalApertureOffsetAttr(
            float((intrinsics[1, 2] - height / 2) * focal / intrinsics[1, 1])
        )
        usd_camera.CreateClippingRangeAttr(Gf.Vec2f(0.01, 100.0))
        transform = np.asarray(camera["world_from_camera"]) @ np.diag([1, -1, -1, 1])
        usd_camera.AddTransformOp().Set(Gf.Matrix4d(*transform.T.flatten().tolist()))
        usd_camera.GetPrim().CreateAttribute("rsi:imageSize", Sdf.ValueTypeNames.Int2).Set(
            Gf.Vec2i(width, height)
        )

    def scene(self, scene: dict) -> list[dict]:
        """Add authored support geometry, optional cabinet, and the public camera."""
        if "table" in scene:
            table = scene["table"]
            self.box("/Scene/Table", table["size"], table["position"], table["color"])
            UsdGeom.Xformable(self.stage.GetPrimAtPath("/Scene/Table")).AddRotateZOp().Set(
                float(np.rad2deg(table.get("orientation_z_rad", 0)))
            )
        joints = []
        if "cabinet" in scene:
            joints = self.cabinet(scene["cabinet"])
            self.drawer_state(scene)
        for prop in scene["props"]:
            self.prop(prop)
        self.camera(scene["camera"])
        return joints

    def drawer_state(self, scene: dict) -> None:
        """Restore the fitted drawer geometry/state when a scene version is rebuilt."""
        update = scene.get("observation_update", {})
        offsets = update.get("visible_interior_offsets_m", {})
        cabinet = scene["cabinet"]
        for drawer in cabinet["drawers"]:
            path = "/Scene/Cabinet/" + drawer["name"]
            UsdGeom.Xformable(self.stage.GetPrimAtPath(path)).AddTranslateOp().Set(
                Gf.Vec3d(float(drawer.get("initial_position_m", 0)), 0, 0)
            )
            if update:
                op = UsdGeom.Xformable(self.stage.GetPrimAtPath(path + "/Front")).GetOrderedXformOps()[0]
                position = list(op.Get())
                position[0] = (cabinet["size"][0] - cabinet["wall_thickness"]) / 2
                op.Set(Gf.Vec3d(*position))
            if "center_cabinet_m" in drawer["handle"]:
                op = UsdGeom.Xformable(self.stage.GetPrimAtPath(path + "/Handle")).GetOrderedXformOps()[0]
                delta = np.asarray(drawer["handle"]["center_cabinet_m"]) - np.asarray(op.Get())
                for suffix in ("Handle", "HandlePost0", "HandlePost1"):
                    op = UsdGeom.Xformable(self.stage.GetPrimAtPath(path + "/" + suffix)).GetOrderedXformOps()[0]
                    op.Set(Gf.Vec3d(*(np.asarray(op.Get()) + delta)))
            for face, axis in (("bottom", 2), ("left", 1), ("right", 1), ("back", 0)):
                part = drawer["name"] + "_" + face
                if part in offsets:
                    op = UsdGeom.Xformable(self.stage.GetPrimAtPath(path + "/" + face.title())).GetOrderedXformOps()[0]
                    position = np.asarray(op.Get())
                    position[axis] += offsets[part]
                    op.Set(Gf.Vec3d(*position))


def build_scene(scene: dict, output_path: str | Path) -> dict:
    """Write a USD asset; all lengths and joint travel are expressed in meters."""
    builder = SceneBuilder(output_path)
    joints = builder.scene(scene)
    builder.stage.GetRootLayer().Save()
    return {"usd_path": str(builder.output_path), "articulation_path": "/Scene/Cabinet",
            "base_path": "/Scene/Cabinet/Base", "joints": joints}
