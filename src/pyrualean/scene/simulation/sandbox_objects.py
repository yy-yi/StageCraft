"""On-demand sandbox positions, collision geometry and coarse spatial relations."""

from itertools import product

import numpy as np
from scipy.spatial.transform import Rotation


class SandboxObjects:
    def __init__(self, spec, entities, dynamic_props, *, stage=None, root="/Scene"):
        self.spec, self.entities, self.dynamic_props = spec, entities, dynamic_props
        self.stage, self.root = stage, root
        self.geometry_cache = {}
        self.object_specs = {obj["name"]: obj for obj in spec.get("object_build", [])}

    def positions(self):
        objects = {}
        if "table" in self.spec:
            objects["table"] = {
                "position_world_m": self.spec["table"]["position"],
                "basis": "authored_static",
            }
        for prop in self.spec["props"]:
            if prop.get("dynamic", False):
                entity = self.dynamic_props[prop["name"]]
                position = entity.data.root_state_w.torch[0, :3].cpu().tolist()
                basis = "physx"
            else:
                position, basis = prop["position"], "authored_static"
            objects["prop:" + prop["name"]] = {"position_world_m": position, "basis": basis}
        if "cabinet" in self.spec:
            entity = self.entities["cabinet"]
            positions = entity.data.body_link_pos_w.torch[0].cpu().tolist()
            parts = {
                name: {"position_world_m": position, "basis": "physx"}
                for name, position in zip(entity.body_names, positions, strict=True)
            }
            objects["cabinet"] = {
                "position_world_m": entity.data.root_state_w.torch[0, :3].cpu().tolist(),
                "reference_part": "articulation_root",
                "parts": parts,
                "basis": "physx",
            }
        for obj in self.spec.get("object_build", []):
            parts = {}
            for body in obj["bodies"]:
                if body["rigid"] and obj["articulation_root"] is not None:
                    entity = self.entities["object:" + obj["name"]]
                    index = entity.body_names.index(body["name"])
                    position = entity.data.body_link_pos_w.torch[0, index].cpu().tolist()
                    basis = "physx"
                elif body["rigid"]:
                    entity = self.dynamic_props["object:" + obj["name"] + "/" + body["name"]]
                    position = entity.data.root_state_w.torch[0, :3].cpu().tolist()
                    basis = "physx"
                else:
                    position, basis = body["pose_world"]["position"], "authored_static"
                parts[body["name"]] = {"position_world_m": position, "basis": basis}
            reference = (
                obj["root_body_path"].rsplit("/", 1)[1]
                if obj["root_body_path"] is not None
                else obj["bodies"][0]["name"]
            )
            objects["object:" + obj["name"]] = {
                **parts[reference],
                "reference_part": reference,
                "parts": parts,
            }
        return objects

    def query(self, action="positions", names=None):
        objects = self.positions()
        if names is not None:
            objects = {name: objects[name] for name in names}
        if action == "positions":
            return objects
        for name, obj in objects.items():
            if "parts" in obj:
                for part_name, part in obj["parts"].items():
                    self._describe_body(name, part_name, part, action == "geometry")
                minimum = np.min(
                    [part["aabb_world_m"]["min_m"] for part in obj["parts"].values()], axis=0
                )
                maximum = np.max(
                    [part["aabb_world_m"]["max_m"] for part in obj["parts"].values()], axis=0
                )
                obj["aabb_world_m"] = self._aabb(minimum, maximum)
            else:
                self._describe_body(name, None, obj, action == "geometry")
        return objects

    def _describe_body(self, name, part, record, include_geometry):
        if name == "table" or name.startswith("prop:"):
            spec = (
                self.spec["table"]
                if name == "table"
                else next(prop for prop in self.spec["props"] if prop["name"] == name[5:])
            )
            quaternion = Rotation.from_euler("z", spec.get("orientation_z_rad", 0)).as_quat()
            if spec.get("dynamic", False):
                quaternion = self.dynamic_props[name[5:]].data.root_state_w.torch[0, 3:7].cpu()
            path = "/Table" if name == "table" else "/" + name[5:]
        elif name == "cabinet":
            entity = self.entities["cabinet"]
            quaternion = entity.data.body_link_quat_w.torch[0, entity.body_names.index(part)].cpu()
            path = "/Cabinet/" + part
        else:
            obj = self.object_specs[name[7:]]
            body = next(body for body in obj["bodies"] if body["name"] == part)
            if body["rigid"] and obj["articulation_root"] is not None:
                entity = self.entities[name]
                quaternion = entity.data.body_link_quat_w.torch[
                    0, entity.body_names.index(part)
                ].cpu()
            elif body["rigid"]:
                quaternion = (
                    self.dynamic_props[name + "/" + part].data.root_state_w.torch[0, 3:7].cpu()
                )
            else:
                w, x, y, z = body["pose_world"]["quaternion_wxyz"]
                quaternion = [x, y, z, w]
            path = body["path"][len("/Scene") :]
        transform = np.eye(4)
        transform[:3, :3] = Rotation.from_quat(quaternion).as_matrix()
        transform[:3, 3] = record["position_world_m"]
        record["quaternion_xyzw"] = np.asarray(quaternion).tolist()
        record.update(self._body_geometry(path, transform, include_geometry))

    def _local_colliders(self, path):
        from pxr import Usd, UsdGeom, UsdPhysics

        if path not in self.geometry_cache:
            body = self.stage.GetPrimAtPath(self.root + path)
            cache = UsdGeom.XformCache()
            body_from_world = np.linalg.inv(np.asarray(cache.GetLocalToWorldTransform(body)).T)
            colliders = []
            for prim in Usd.PrimRange(body):
                if not prim.HasAPI(UsdPhysics.CollisionAPI):
                    continue
                transform = body_from_world @ np.asarray(cache.GetLocalToWorldTransform(prim)).T
                if prim.IsA(UsdGeom.Mesh):
                    mesh = UsdGeom.Mesh(prim)
                    collider = {
                        "type": "convex_mesh",
                        "vertices": list(map(list, mesh.GetPointsAttr().Get())),
                        "face_vertex_counts": list(mesh.GetFaceVertexCountsAttr().Get()),
                        "face_vertex_indices": list(mesh.GetFaceVertexIndicesAttr().Get()),
                    }
                elif prim.IsA(UsdGeom.Cylinder):
                    cylinder = UsdGeom.Cylinder(prim)
                    collider = {
                        "type": "cylinder",
                        "radius_m": cylinder.GetRadiusAttr().Get(),
                        "length_m": cylinder.GetHeightAttr().Get(),
                        "axis": cylinder.GetAxisAttr().Get(),
                    }
                else:
                    raise ValueError(
                        f"Unsupported sandbox collision geometry: {prim.GetTypeName()}"
                    )
                colliders.append({**collider, "body_from_geometry": transform.tolist()})
            if not colliders:
                raise ValueError(f"Sandbox body {path} has no collision geometry")
            self.geometry_cache[path] = colliders
        return self.geometry_cache[path]

    @staticmethod
    def _collider_range(collider, transform):
        if collider["type"] == "convex_mesh":
            vertices = np.asarray(collider["vertices"]) @ transform[:3, :3].T + transform[:3, 3]
            return vertices.min(axis=0), vertices.max(axis=0)
        axis = "XYZ".index(collider["axis"])
        radial = [index for index in range(3) if index != axis]
        extent = collider["radius_m"] * np.linalg.norm(transform[:3, radial], axis=1) + collider[
            "length_m"
        ] / 2 * np.abs(transform[:3, axis])
        return transform[:3, 3] - extent, transform[:3, 3] + extent

    @staticmethod
    def _aabb(minimum, maximum):
        return {
            "min_m": minimum.tolist(),
            "max_m": maximum.tolist(),
            "center_m": ((minimum + maximum) / 2).tolist(),
            "size_m": (maximum - minimum).tolist(),
        }

    def _body_geometry(self, path, world_from_body, include_geometry):
        local_ranges, world_ranges, geometry = [], [], []
        for collider in self._local_colliders(path):
            local_transform = np.asarray(collider["body_from_geometry"])
            world_transform = world_from_body @ local_transform
            local_ranges.append(self._collider_range(collider, local_transform))
            world_ranges.append(self._collider_range(collider, world_transform))
            if include_geometry:
                geometry.append({**collider, "world_from_geometry": world_transform.tolist()})
        local_minimum = np.min([bounds[0] for bounds in local_ranges], axis=0)
        local_maximum = np.max([bounds[1] for bounds in local_ranges], axis=0)
        minimum = np.min([bounds[0] for bounds in world_ranges], axis=0)
        maximum = np.max([bounds[1] for bounds in world_ranges], axis=0)
        center = (local_minimum + local_maximum) / 2
        half_extents = (local_maximum - local_minimum) / 2
        corners = np.asarray(list(product((-1, 1), repeat=3))) * half_extents + center
        result = {
            "bounds_basis": "authored_collision_shapes_at_current_pose; no contact_offsets",
            "aabb_world_m": self._aabb(minimum, maximum),
            "obb_world_m": {
                "basis": "body_axes_enclosing_box; not minimum_volume",
                "center_m": (world_from_body[:3, :3] @ center + world_from_body[:3, 3]).tolist(),
                "half_extents_m": half_extents.tolist(),
                "axes_world_columns": world_from_body[:3, :3].tolist(),
                "corners_world_m": (
                    corners @ world_from_body[:3, :3].T + world_from_body[:3, 3]
                ).tolist(),
            },
        }
        if include_geometry:
            result["collision_geometry"] = geometry
        return result


class SandboxRelations:
    """Coarse geometric relations between world AABBs, not physical contacts."""

    def __init__(self, objects, tolerance_m):
        self.names = list(objects)
        self.bounds = [
            (obj["aabb_world_m"]["min_m"], obj["aabb_world_m"]["max_m"]) for obj in objects.values()
        ]
        self.tolerance_m = tolerance_m

    def evaluate(self):
        bounds = np.asarray(self.bounds, dtype=float)
        pairs = []
        for index, name_a in enumerate(self.names):
            minimum_a, maximum_a = bounds[index]
            for other_index in range(index + 1, len(self.names)):
                minimum_b, maximum_b = bounds[other_index]
                overlap = np.minimum(maximum_a, maximum_b) - np.maximum(minimum_a, minimum_b)
                distance = float(np.linalg.norm(np.maximum(-overlap, 0.0)))
                if distance > self.tolerance_m:
                    relation = "separated"
                elif bool(np.all(overlap > self.tolerance_m)):
                    relation = "overlap"
                else:
                    relation = "touch"
                pairs.append(
                    {
                        "object_a": name_a,
                        "object_b": self.names[other_index],
                        "basis": "world_aabb_only",
                        "aabb_relation": relation,
                        "aabb_contains": {
                            "a_contains_b": bool(
                                np.all(minimum_a <= minimum_b + self.tolerance_m)
                                and np.all(maximum_a >= maximum_b - self.tolerance_m)
                            ),
                            "b_contains_a": bool(
                                np.all(minimum_b <= minimum_a + self.tolerance_m)
                                and np.all(maximum_b >= maximum_a - self.tolerance_m)
                            ),
                        },
                        "distance_lower_bound_m": distance,
                    }
                )
        return pairs
