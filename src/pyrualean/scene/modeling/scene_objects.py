"""Build observed coarse objects, validate authored USD, and draw CPU previews.

Object/part poses use metres, column vectors and quaternion_wxyz. Part poses
describe the zero-joint configuration in the object's frame; joint frames are
body-local (world-local for parent=None). Revolute inputs are radians; USD
revolute limits are degrees. Initial joint positions are propagated into body
poses once. A relation such as inside/on is semantic and never creates a joint.
Static validation and CPU drawings do not establish PhysX or hardware safety.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from pyrualean.scene.modeling.usd_scene import SceneBuilder


def pose_matrix(pose: dict) -> np.ndarray:
    """Convert a finite, normalized WXYZ pose at the public input boundary."""
    position = np.asarray(pose["position"], dtype=float)
    quaternion = np.asarray(pose["quaternion_wxyz"], dtype=float)
    if (position.shape != (3,) or quaternion.shape != (4,)
            or not np.isfinite(np.r_[position, quaternion]).all()
            or not np.isclose(np.linalg.norm(quaternion), 1, atol=1e-6)):
        raise ValueError("Pose requires finite position[3] and normalized quaternion_wxyz[4]")
    matrix = np.eye(4)
    matrix[:3, :3] = Rotation.from_quat(quaternion[[1, 2, 3, 0]]).as_matrix()
    matrix[:3, 3] = position
    return matrix


def matrix_pose(matrix: np.ndarray) -> dict:
    quaternion = Rotation.from_matrix(matrix[:3, :3]).as_quat()
    return {"position": matrix[:3, 3].tolist(),
            "quaternion_wxyz": quaternion[[3, 0, 1, 2]].tolist()}


def joint_motion(joint: dict) -> np.ndarray:
    motion = np.eye(4)
    if joint["type"] == "fixed":
        return motion
    axis = np.eye(3)["XYZ".index(joint["axis"])]
    if joint["type"] == "prismatic":
        motion[:3, 3] = axis * joint["initial_position"]
    else:
        motion[:3, :3] = Rotation.from_rotvec(axis * joint["initial_position"]).as_matrix()
    return motion


def validate_geometry(geometry: dict) -> None:
    """Reject invalid collision geometry before creating an output version."""
    kind = geometry["type"]
    if kind == "box":
        dimensions = np.asarray(geometry["size"], dtype=float)
        valid = dimensions.shape == (3,)
    elif kind == "cylinder":
        dimensions = np.asarray([geometry["radius"], geometry["length"]], dtype=float)
        valid = geometry["axis"] in ("X", "Y", "Z")
    elif kind == "convex_mesh":
        points = np.asarray(geometry["vertices"], dtype=float)
        faces = geometry["faces"]
        if points.ndim != 2 or points.shape[1] != 3 or len(points) < 4 or not np.isfinite(points).all():
            raise ValueError("Convex mesh requires at least four finite XYZ vertices")
        edges = Counter()
        for face in faces:
            if (len(face) < 3 or len(set(face)) != len(face)
                    or any(not isinstance(index, int) or not 0 <= index < len(points) for index in face)):
                raise ValueError("Mesh face contains invalid vertex indices")
            vertices = points[face]
            normal = np.cross(vertices[1] - vertices[0], vertices[2] - vertices[0])
            length = np.linalg.norm(normal)
            if length < 1e-12:
                raise ValueError("Mesh face is degenerate")
            distances = (points - vertices[0]) @ (normal / length)
            if (np.max(np.abs(distances[face])) > 1e-7
                    or np.min(distances) < -1e-7 and np.max(distances) > 1e-7):
                raise ValueError("Mesh faces must be planar convex-hull support faces")
            edges.update(tuple(sorted((a, b))) for a, b in zip(face, face[1:] + face[:1]))
        if not edges or set(edges.values()) != {2} or ConvexHull(points).volume <= 1e-12:
            raise ValueError("Convex collision mesh must be a closed, nonzero-volume surface")
        return
    else:
        raise ValueError(f"Unknown geometry type: {kind}")
    if not valid or not np.isfinite(dimensions).all() or np.any(dimensions <= 0):
        raise ValueError("Geometry dimensions must be finite and positive; cylinder axis is X/Y/Z")


class SceneObjects:
    """Create new versions only; callers decide when a candidate is imported."""

    def __init__(self):
        self.receipt = None

    def _check_objects(self, objects: list[dict]) -> None:
        names = [obj["name"] for obj in objects]
        if len(names) != len(set(names)) or not names:
            raise ValueError("Objects require nonempty unique names")
        for obj in objects:
            if not Sdf.Path.IsValidIdentifier(obj["name"]) or obj["frame"] != "reconstruction_scene":
                raise ValueError("Object name must be a USD identifier; frame must be reconstruction_scene")
            pose_matrix(obj["pose"])
            if not obj["evidence"]:
                raise ValueError("Object evidence must describe measurements or declared priors")
            parts = {part["name"]: part for part in obj["parts"]}
            if len(parts) != len(obj["parts"]) or not parts:
                raise ValueError("Object parts require nonempty unique names")
            for part in parts.values():
                if not Sdf.Path.IsValidIdentifier(part["name"]) or part["name"] == "Joints":
                    raise ValueError("Part name must be a USD identifier other than Joints")
                pose_matrix(part["pose"])
                validate_geometry(part["geometry"])
                color = np.asarray(part["color"])
                if color.shape != (3,) or not np.isfinite(color).all() or np.any((color < 0) | (color > 1)):
                    raise ValueError("Part color must contain three values in [0,1]")
                if part["rigid"] and (not np.isfinite(part["mass"]) or part["mass"] <= 0):
                    raise ValueError("Rigid parts require positive mass in kilograms")
            children, joints = set(), set()
            for joint in obj["joints"]:
                if (not Sdf.Path.IsValidIdentifier(joint["name"]) or joint["name"] in joints
                        or joint["type"] not in ("fixed", "prismatic", "revolute")
                        or joint["child"] in children or joint["child"] not in parts
                        or joint["parent"] == joint["child"]
                        or joint["parent"] is not None and joint["parent"] not in parts):
                    raise ValueError("Joint requires a unique name/child and existing, distinct bodies")
                children.add(joint["child"])
                joints.add(joint["name"])
                pose_matrix(joint["parent_frame"])
                pose_matrix(joint["child_frame"])
                if joint["type"] != "fixed":
                    low, high = joint["limits"]
                    if (joint["axis"] not in ("X", "Y", "Z")
                            or not np.isfinite([low, high, joint["initial_position"]]).all()
                            or not low <= joint["initial_position"] <= high or low >= high):
                        raise ValueError("Joint initial_position must lie within finite increasing SI limits")
            if obj["joints"] and not all(part["rigid"] for part in parts.values()):
                raise ValueError("Articulated parts must be rigid; fix a base with an explicit world fixed joint")
            self._body_poses(obj)

    def _body_poses(self, obj: dict) -> tuple[dict, str | None]:
        """Propagate one tree, checking its zero-position joint-frame constraints."""
        object_pose = pose_matrix(obj["pose"])
        zero = {part["name"]: object_pose @ pose_matrix(part["pose"]) for part in obj["parts"]}
        incoming = {joint["child"]: joint for joint in obj["joints"]}
        roots = [name for name in zero if name not in incoming or incoming[name]["parent"] is None]
        if obj["joints"] and len(roots) != 1:
            raise ValueError("An articulated object must have one connected body tree")
        poses = {name: matrix.copy() for name, matrix in zero.items() if name not in incoming}
        pending = list(obj["joints"])
        while pending:
            ready = [joint for joint in pending if joint["parent"] is None or joint["parent"] in poses]
            if not ready:
                raise ValueError("Joint graph contains a cycle or disconnected parent")
            for joint in ready:
                parent = joint["parent"]
                parent_frame = pose_matrix(joint["parent_frame"])
                child_frame = pose_matrix(joint["child_frame"])
                zero_parent = np.eye(4) if parent is None else zero[parent]
                if not np.allclose(zero_parent @ parent_frame, zero[joint["child"]] @ child_frame, atol=1e-7):
                    raise ValueError(f"Zero-position joint frames disagree: {obj['name']}/{joint['name']}")
                current_parent = np.eye(4) if parent is None else poses[parent]
                poses[joint["child"]] = current_parent @ parent_frame @ joint_motion(joint) @ np.linalg.inv(child_frame)
                pending.remove(joint)
        return poses, roots[0] if obj["joints"] else None

    def _write_object(self, builder: SceneBuilder, obj: dict) -> dict:
        root_path = "/Scene/Objects/" + obj["name"]
        root = UsdGeom.Xform.Define(builder.stage, root_path)
        object_pose = pose_matrix(obj["pose"])
        root.AddTransformOp().Set(Gf.Matrix4d(*object_pose.T.ravel().tolist()))
        poses, root_body = self._body_poses(obj)
        bodies = []
        for part in obj["parts"]:
            path = root_path + "/" + part["name"]
            link = UsdGeom.Xform.Define(builder.stage, path)
            local_pose = np.linalg.inv(object_pose) @ poses[part["name"]]
            link.AddTransformOp().Set(Gf.Matrix4d(*local_pose.T.ravel().tolist()))
            geometry_path = path + "/Geometry"
            builder.geometry(geometry_path, part["geometry"], [0, 0, 0], part["color"])
            if part["rigid"]:
                UsdPhysics.RigidBodyAPI.Apply(link.GetPrim())
                UsdPhysics.MassAPI.Apply(link.GetPrim()).CreateMassAttr(part["mass"])
            bodies.append({"name": part["name"], "path": path, "rigid": part["rigid"],
                           "mass_kg": part["mass"] if part["rigid"] else None,
                           "pose_world": matrix_pose(poses[part["name"]]), "geometry_path": geometry_path})
        joints = [self._write_joint(builder.stage, root_path, joint) for joint in obj["joints"]]
        if joints:
            UsdPhysics.ArticulationRootAPI.Apply(root.GetPrim())
        return {"name": obj["name"], "root_path": root_path,
                "articulation_root": root_path if joints else None,
                "root_body_path": root_path + "/" + root_body if root_body else None,
                "root_pose_world": matrix_pose(poses[root_body]) if root_body else None,
                "body_paths": [body["path"] for body in bodies], "bodies": bodies, "joints": joints,
                "relation": obj.get("relation"), "evidence": obj["evidence"],
                "observation_identity": obj["observation_identity"]}

    def _write_joint(self, stage, root_path: str, spec: dict) -> dict:
        kind = spec["type"]
        schema = {"fixed": UsdPhysics.FixedJoint, "prismatic": UsdPhysics.PrismaticJoint,
                  "revolute": UsdPhysics.RevoluteJoint}[kind]
        path = root_path + "/Joints/" + spec["name"]
        joint = schema.Define(stage, path)
        parent = root_path + "/" + spec["parent"] if spec["parent"] is not None else None
        child = root_path + "/" + spec["child"]
        joint.CreateBody0Rel().SetTargets([Sdf.Path(parent)] if parent else [])
        joint.CreateBody1Rel().SetTargets([Sdf.Path(child)])
        for index, frame in enumerate((spec["parent_frame"], spec["child_frame"])):
            position, quaternion = frame["position"], frame["quaternion_wxyz"]
            getattr(joint, f"CreateLocalPos{index}Attr")().Set(Gf.Vec3f(*position))
            getattr(joint, f"CreateLocalRot{index}Attr")().Set(Gf.Quatf(quaternion[0], Gf.Vec3f(*quaternion[1:])))
        joint.CreateCollisionEnabledAttr(False)
        record = {"name": spec["name"], "path": path, "type": kind,
                  "parent_body_path": parent, "child_body_path": child,
                  "parent_frame": spec["parent_frame"], "child_frame": spec["child_frame"]}
        if kind != "fixed":
            joint.CreateAxisAttr(spec["axis"])
            limits = np.asarray(spec["limits"], dtype=float)
            authored = np.rad2deg(limits) if kind == "revolute" else limits
            joint.CreateLowerLimitAttr(float(authored[0]))
            joint.CreateUpperLimitAttr(float(authored[1]))
            record.update({"axis": spec["axis"], "limits": limits.tolist(),
                           "initial_position": spec["initial_position"],
                           "input_unit": "rad" if kind == "revolute" else "m",
                           "usd_limit_unit": "deg" if kind == "revolute" else "m"})
        return record

    def build(self, objects: list[dict], output: Path, base_scene: dict | None,
              observation_identity: dict) -> dict:
        """Write a new candidate; receipt appears only after static validation passes."""
        self.receipt = None
        identity = {key: observation_identity[key] for key in ("world_instance_id", "frame_id", "world_frame")}
        if len(objects) != len({obj["name"] for obj in objects}):
            raise ValueError("Input objects must have unique names")
        scene = json.loads(json.dumps(base_scene)) if base_scene is not None else {}
        combined = {obj["name"]: obj for obj in scene.get("objects", [])}
        replaced = {obj["name"] for obj in objects}
        for name, obj in combined.items():
            if name in replaced:
                continue
            evidence = obj["evidence"]
            if isinstance(evidence, list):
                evidence = {"prior_evidence": evidence}
            if "observation_identity" in obj:
                prior_identity = obj["observation_identity"]
            elif "prior_observation_identity" in evidence:
                prior_identity = evidence["prior_observation_identity"]
            else:
                prior_identity = scene.get("object_observation_identity")
            obj["observation_identity"] = prior_identity
            obj["evidence"] = {**evidence, "status": "prior_not_reobserved",
                               "prior_observation_identity": prior_identity,
                               "source_identity_status": "known" if prior_identity is not None else "unknown",
                               "requires_current_public_remeasurement": True}
        combined.update({obj["name"]: obj for obj in objects})
        objects = json.loads(json.dumps(list(combined.values())))
        for obj in objects:
            if obj["name"] in replaced:
                obj["observation_identity"] = identity
        if objects:
            self._check_objects(objects)
        elif not all(key in scene for key in ("cabinet", "table", "camera", "props")):
            raise ValueError("Empty objects require a complete legacy cabinet/table/camera/props scene")
        output = Path(output).resolve()
        output.mkdir(parents=True, exist_ok=False)
        builder = SceneBuilder(output / "scene.usda")
        legacy_build = None
        if "camera" in scene:
            joints = builder.scene(scene)
        if "cabinet" in scene:
            legacy_build = {"usd_path": str(builder.output_path), "articulation_path": "/Scene/Cabinet",
                            "base_path": "/Scene/Cabinet/Base", "joints": joints}
        records = [self._write_object(builder, obj) for obj in objects]
        builder.stage.GetRootLayer().Save()
        scene.update({"objects": objects, "object_build": records,
                      "object_observation_identity": identity})
        scene_path = output / "scene.json"
        scene_path.write_text(json.dumps(scene, indent=2) + "\n")
        receipt = {"schema_version": 1, "scene_usda": str(builder.output_path),
                   "scene_json": str(scene_path), "observation_identity": identity,
                   "objects": records, "frame": "reconstruction_scene", "metres_per_unit": 1,
                   "legacy_build": legacy_build,
                   "up_axis": "Z", "quaternion_order": "wxyz", "physx_validated": False,
                   "whole_robot_safety_validated": False, "relation_creates_joint": False}
        validation = self.validate(receipt)
        (output / "validation.json").write_text(json.dumps(validation, indent=2) + "\n")
        receipt.update({"status": "cpu_usd_validated_candidate", "validation": validation,
                        "receipt_path": str(output / "receipt.json")})
        (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        self.receipt = receipt
        return receipt

    def _validate_legacy(self, stage, receipt: dict, cache, transforms) -> tuple[dict, int]:
        """Check the cabinet assembly and actual oriented geometry authored by SceneBuilder."""
        scene = json.loads(Path(receipt["scene_json"]).read_text())
        cabinet, legacy = scene["cabinet"], receipt["legacy_build"]
        root = stage.GetPrimAtPath(legacy["articulation_path"])
        if not root or not root.HasAPI(UsdPhysics.ArticulationRootAPI):
            raise ValueError("Legacy cabinet articulation root is missing")
        expected = np.eye(4)
        expected[:3, :3] = Rotation.from_euler("z", cabinet.get("orientation_z_rad", 0)).as_matrix()
        expected[:3, 3] = cabinet["position"]
        np.testing.assert_allclose(np.asarray(transforms.GetLocalToWorldTransform(root)).T,
                                   expected, atol=2e-7)
        shapes = {legacy["base_path"]: ["Bottom", "Top", "Back", "Left", "Right"]}
        for drawer in cabinet["drawers"]:
            shapes["/Scene/Cabinet/" + drawer["name"]] = [
                "Bottom", "Back", "Left", "Right", "Front", "Handle", "HandlePost0", "HandlePost1"]
        bounds = {}
        for body in shapes:
            prim = stage.GetPrimAtPath(body)
            if not prim or not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                raise ValueError("Legacy cabinet rigid body is missing: " + body)
            if UsdPhysics.MassAPI(prim).GetMassAttr().Get() <= 0:
                raise ValueError("Legacy cabinet body requires positive mass")
        shapes.update({"/Scene/Table": [], **{"/Scene/" + prop["name"]: [] for prop in scene["props"]}})
        for body, children in shapes.items():
            for path in ([body + "/" + child for child in children] if children else [body]):
                prim = stage.GetPrimAtPath(path)
                if (not prim or not prim.HasAPI(UsdPhysics.CollisionAPI)
                        or not (prim.IsA(UsdGeom.Mesh) or prim.IsA(UsdGeom.Cylinder))):
                    raise ValueError("Legacy collision geometry is missing: " + path)
                low_high = cache.ComputeWorldBound(prim).ComputeAlignedRange()
                low, high = np.asarray(low_high.GetMin()), np.asarray(low_high.GetMax())
                if not np.isfinite(np.r_[low, high]).all() or np.any(high <= low):
                    raise ValueError("Legacy shape bounds must have finite positive XYZ extents")
            bound = cache.ComputeWorldBound(stage.GetPrimAtPath(body)).ComputeAlignedRange()
            bounds[body] = {"min_m": list(bound.GetMin()), "max_m": list(bound.GetMax())}
        if not stage.GetPrimAtPath("/Scene/Camera").IsA(UsdGeom.Camera):
            raise ValueError("Legacy camera is missing")
        specs = [{"path": "/Scene/Cabinet/WorldFixed", "parent": None,
                  "child": legacy["base_path"], "initial": 0.0}]
        specs += [{"path": joint["path"], "parent": legacy["base_path"],
                   "child": joint["body"], "initial": drawer.get("initial_position_m", 0),
                   "limits": [0.0, drawer["travel"]]}
                  for joint, drawer in zip(legacy["joints"], cabinet["drawers"], strict=True)]
        for spec in specs:
            joint = UsdPhysics.Joint.Get(stage, spec["path"])
            kind = UsdPhysics.PrismaticJoint if spec["parent"] else UsdPhysics.FixedJoint
            if not joint or not joint.GetPrim().IsA(kind):
                raise ValueError("Legacy joint is missing: " + spec["path"])
            targets = ([spec["parent"]] if spec["parent"] else [], [spec["child"]])
            frames = []
            for index, expected_targets in enumerate(targets):
                if [str(path) for path in getattr(joint, f"GetBody{index}Rel")().GetTargets()] != expected_targets:
                    raise ValueError("Legacy joint body relationship differs from assembly")
                position = getattr(joint, f"GetLocalPos{index}Attr")().Get()
                rotation = getattr(joint, f"GetLocalRot{index}Attr")().Get()
                frames.append(pose_matrix({"position": list(position),
                    "quaternion_wxyz": [rotation.GetReal(), *rotation.GetImaginary()]}))
            parent = (np.asarray(transforms.GetLocalToWorldTransform(stage.GetPrimAtPath(spec["parent"]))).T
                      if spec["parent"] else np.eye(4))
            child = np.asarray(transforms.GetLocalToWorldTransform(stage.GetPrimAtPath(spec["child"]))).T
            motion = np.eye(4)
            motion[0, 3] = spec["initial"]
            np.testing.assert_allclose(parent @ frames[0] @ motion, child @ frames[1], atol=2e-7)
            if spec["parent"]:
                slide = UsdPhysics.PrismaticJoint(joint)
                if slide.GetAxisAttr().Get() != "X":
                    raise ValueError("Legacy drawer joint axis must remain local X")
                np.testing.assert_allclose([slide.GetLowerLimitAttr().Get(), slide.GetUpperLimitAttr().Get()],
                                           spec["limits"], atol=1e-7)
        return bounds, len(specs)

    def validate(self, receipt: dict) -> dict:
        """Read real USD transforms, collision shapes, body relationships and limits."""
        stage = Usd.Stage.Open(receipt["scene_usda"])
        if UsdGeom.GetStageMetersPerUnit(stage) != 1 or UsdGeom.GetStageUpAxis(stage) != "Z":
            raise ValueError("USD must use metres and Z-up")
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
        transforms = UsdGeom.XformCache()
        bounds, joint_count = {}, 0
        if receipt.get("legacy_build") is not None:
            bounds, joint_count = self._validate_legacy(stage, receipt, cache, transforms)
        if not receipt["objects"] and not bounds:
            raise ValueError("Scene contains no validated geometry")
        for obj in receipt["objects"]:
            if obj["articulation_root"] and not stage.GetPrimAtPath(obj["root_path"]).HasAPI(UsdPhysics.ArticulationRootAPI):
                raise ValueError("Articulation root is missing")
            for body in obj["bodies"]:
                prim = stage.GetPrimAtPath(body["path"])
                actual = np.asarray(transforms.GetLocalToWorldTransform(prim)).T
                np.testing.assert_allclose(actual, pose_matrix(body["pose_world"]), atol=2e-7)
                if prim.HasAPI(UsdPhysics.RigidBodyAPI) != body["rigid"]:
                    raise ValueError("Rigid-body schema differs from declared part")
                if body["rigid"]:
                    np.testing.assert_allclose(UsdPhysics.MassAPI(prim).GetMassAttr().Get(), body["mass_kg"], rtol=1e-6)
                shape = stage.GetPrimAtPath(body["geometry_path"])
                if not shape.HasAPI(UsdPhysics.CollisionAPI):
                    raise ValueError("Part geometry has no collision schema")
                if (shape.IsA(UsdGeom.Mesh)
                        and UsdPhysics.MeshCollisionAPI(shape).GetApproximationAttr().Get() != "convexHull"):
                    raise ValueError("Mesh collision must use convexHull")
                bound = cache.ComputeWorldBound(shape).ComputeAlignedRange()
                low, high = np.asarray(bound.GetMin()), np.asarray(bound.GetMax())
                if not np.isfinite(np.r_[low, high]).all() or np.any(high <= low):
                    raise ValueError("Shape bounds must be finite with positive XYZ extents")
                bounds[body["path"]] = {"min_m": low.tolist(), "max_m": high.tolist()}
            for spec in obj["joints"]:
                joint = UsdPhysics.Joint.Get(stage, spec["path"])
                frames = []
                for index, frame in enumerate((spec["parent_frame"], spec["child_frame"])):
                    position = getattr(joint, f"GetLocalPos{index}Attr")().Get()
                    rotation = getattr(joint, f"GetLocalRot{index}Attr")().Get()
                    actual_frame = {"position": list(position),
                                    "quaternion_wxyz": [rotation.GetReal(), *rotation.GetImaginary()]}
                    matrix = pose_matrix(actual_frame)
                    np.testing.assert_allclose(matrix, pose_matrix(frame), atol=2e-7)
                    frames.append(matrix)
                if ([str(path) for path in joint.GetBody0Rel().GetTargets()] != ([spec["parent_body_path"]] if spec["parent_body_path"] else [])
                        or [str(path) for path in joint.GetBody1Rel().GetTargets()] != [spec["child_body_path"]]):
                    raise ValueError("Joint body relationships differ from the assembly")
                parent = (np.eye(4) if spec["parent_body_path"] is None else
                          np.asarray(transforms.GetLocalToWorldTransform(stage.GetPrimAtPath(spec["parent_body_path"]))).T)
                child = np.asarray(transforms.GetLocalToWorldTransform(stage.GetPrimAtPath(spec["child_body_path"]))).T
                np.testing.assert_allclose(parent @ frames[0] @ joint_motion(spec), child @ frames[1], atol=2e-7)
                if spec["type"] != "fixed":
                    prim = joint.GetPrim()
                    authored = np.asarray([prim.GetAttribute("physics:lowerLimit").Get(), prim.GetAttribute("physics:upperLimit").Get()])
                    expected = np.rad2deg(spec["limits"]) if spec["type"] == "revolute" else spec["limits"]
                    np.testing.assert_allclose(authored, expected, rtol=1e-6, atol=1e-7)
                    if prim.GetAttribute("physics:axis").Get() != spec["axis"]:
                        raise ValueError("Joint axis differs from declaration")
                joint_count += 1
        return {"passed": True, "scope": "CPU authored USD only; not PhysX cooking, task success or safety",
                "body_bounds": bounds, "joint_count": joint_count, "physx_validated": False}

    def preview(self, scene_asset: dict | str | Path, output: Path, camera: dict | None = None) -> dict:
        """Draw actual authored surfaces as an isometric view and a calibrated projection."""
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import PolyCollection
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection

        if isinstance(scene_asset, dict):
            receipt = scene_asset
        else:
            path = Path(scene_asset).resolve()
            if path.suffix in (".usd", ".usda", ".usdc"):
                receipt = {"scene_usda": str(path), "scene_json": str(path.with_suffix(".json"))}
            else:
                receipt = json.loads(path.read_text())
                if "scene_usda" not in receipt:
                    receipt = {"scene_usda": str(path.with_suffix(".usda")), "scene_json": str(path)}
        stage = Usd.Stage.Open(receipt["scene_usda"])
        scene = json.loads(Path(receipt["scene_json"]).read_text())
        if camera is None:
            camera = scene.get("camera")
        output = Path(output).resolve()
        output.mkdir(parents=True, exist_ok=False)
        faces, colors = self._preview_faces(stage)
        figure = plt.figure(figsize=(8, 6), constrained_layout=True)
        axis = figure.add_subplot(111, projection="3d")
        axis.add_collection3d(Poly3DCollection(np.asarray(faces), facecolors=colors, edgecolors="0.3", linewidths=0.3))
        points = np.concatenate(faces)
        low, high = points.min(0), points.max(0)
        center, radius = (low + high) / 2, max(float(np.max(high - low)) / 2, 0.01)
        axis.set(xlim=(center[0] - radius, center[0] + radius), ylim=(center[1] - radius, center[1] + radius),
                 zlim=(center[2] - radius, center[2] + radius), xlabel="X (m)", ylabel="Y (m)", zlabel="Z (m)",
                 title="Authored coarse mesh / CPU isometric (not Kit)")
        axis.set_box_aspect([1, 1, 1])
        figure.savefig(output / "isometric.png", dpi=140)
        plt.close(figure)
        paths = {"isometric": str(output / "isometric.png"), "projection": None,
                 "scope": "CPU projection of authored USD surfaces; no physics or visibility validation"}
        if camera is not None:
            camera_from_world = np.linalg.inv(np.asarray(camera["world_from_camera"]))
            projected = []
            for face, color in zip(faces, colors):
                local = face @ camera_from_world[:3, :3].T + camera_from_world[:3, 3]
                if np.min(local[:, 2]) <= 0.001:
                    continue
                pixels = local @ np.asarray(camera["intrinsics"]).T
                projected.append((float(np.mean(local[:, 2])), pixels[:, :2] / pixels[:, 2:], color))
            projected.sort(key=lambda item: item[0], reverse=True)
            figure, axis = plt.subplots(figsize=(8, 6), constrained_layout=True)
            axis.add_collection(PolyCollection([item[1] for item in projected], facecolors=[item[2] for item in projected],
                                               edgecolors="0.3", linewidths=0.3))
            width, height = camera["image_size"]
            axis.set(xlim=(0, width), ylim=(height, 0), aspect="equal",
                     title="Calibrated coarse mesh / CPU projection (not Kit)")
            figure.savefig(output / "projection.png", dpi=140)
            plt.close(figure)
            paths["projection"] = str(output / "projection.png")
        (output / "preview.json").write_text(json.dumps(paths, indent=2) + "\n")
        return paths

    def _preview_faces(self, stage) -> tuple[list, list]:
        """Tessellate USD meshes/cylinders for display, keeping their real transforms."""
        cache = UsdGeom.XformCache()
        faces, colors = [], []
        for prim in stage.Traverse():
            if prim.IsA(UsdGeom.Mesh):
                mesh = UsdGeom.Mesh(prim)
                points = np.asarray(mesh.GetPointsAttr().Get())
                counts = mesh.GetFaceVertexCountsAttr().Get()
                indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
                polygons = np.split(indices, np.cumsum(counts)[:-1])
            elif prim.IsA(UsdGeom.Cylinder):
                cylinder = UsdGeom.Cylinder(prim)
                count = 48
                angles = np.arange(count) * 2 * np.pi / count
                cross = cylinder.GetRadiusAttr().Get() * np.c_[np.cos(angles), np.sin(angles)]
                points = np.concatenate([np.c_[np.full(count, x), cross]
                                         for x in (-cylinder.GetHeightAttr().Get() / 2, cylinder.GetHeightAttr().Get() / 2)])
                points = np.roll(points, "XYZ".index(cylinder.GetAxisAttr().Get()), axis=1)
                polygons = [np.arange(count)[::-1], np.arange(count, 2 * count)]
                polygons += [np.array([k, (k + 1) % count, count + (k + 1) % count, count + k]) for k in range(count)]
            else:
                continue
            transform = np.asarray(cache.GetLocalToWorldTransform(prim)).T
            points = points @ transform[:3, :3].T + transform[:3, 3]
            color = np.asarray(UsdGeom.Gprim(prim).GetDisplayColorAttr().Get())[0]
            # Mixed-size polygons trigger uninitialized padding in Matplotlib's
            # 3D autoscaling. Triangulate the actual convex faces before drawing.
            for polygon in polygons:
                triangles = [points[[polygon[0], polygon[index], polygon[index + 1]]]
                             for index in range(1, len(polygon) - 1)]
                faces.extend(triangles)
                colors.extend([color] * len(triangles))
        if not faces:
            raise ValueError("Scene contains no supported surfaces to preview")
        return faces, colors
