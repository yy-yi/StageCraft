"""Optical-axis depth in metres from calibrated, synchronized RGB views."""

import argparse
import atexit
import contextlib
import io
import os
import struct
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np


def fuse_depth_views(depths, intrinsics, world_from_camera, *, relative_tolerance=0.05):
    """Average agreeing predictions after nearest-pixel, z-buffered reprojection.

    The fixed relative gate compares each projected surface to the target prediction.
    Holes and disagreements leave the target unchanged. Camera poses are optical C2W.
    """
    clouds = []
    for depth, k in zip(depths, intrinsics, strict=True):
        v, u = np.nonzero(np.isfinite(depth) & (depth > 0))
        pixels = np.stack([u, v, np.ones_like(u)])
        clouds.append((np.linalg.inv(k) @ pixels) * depth[v, u])

    fused = []
    for i, target in enumerate(depths):
        height, width = target.shape
        total = target.astype(np.float64)
        count = np.ones_like(target, dtype=np.int32)
        camera_from_world = np.linalg.inv(world_from_camera[i])
        for j, cloud in enumerate(clouds):
            if i == j:
                continue
            transform = camera_from_world @ world_from_camera[j]
            xyz = transform[:3, :3] @ cloud + transform[:3, 3:4]
            xyz = xyz[:, xyz[2] > 0]
            uvz = intrinsics[i] @ xyz
            uv = uvz[:2] / uvz[2]
            inside = (
                (uv[0] >= -0.5) & (uv[0] < width - 0.5) & (uv[1] >= -0.5) & (uv[1] < height - 0.5)
            )
            u, v = np.floor(uv[:, inside] + 0.5).astype(np.intp)
            projected = np.full(target.shape, np.inf)
            np.minimum.at(projected, (v, u), xyz[2, inside])
            visible = np.isfinite(projected) & np.isfinite(target) & (target > 0)
            agrees = np.zeros_like(visible)
            agrees[visible] = (
                np.abs(projected[visible] - target[visible]) <= relative_tolerance * target[visible]
            )
            total[agrees] += projected[agrees]
            count[agrees] += 1
        fused.append((total / count).astype(np.float32))
    return fused


def _write_arrays(stream, **arrays):
    packet = io.BytesIO()
    np.savez(packet, **arrays)
    data = packet.getbuffer()
    stream.write(struct.pack("!Q", len(data)))
    stream.write(data)
    stream.flush()


def _read_arrays(stream):
    header = stream.read(8)
    if not header:
        return None
    (size,) = struct.unpack("!Q", header)
    with np.load(io.BytesIO(stream.read(size)), allow_pickle=False) as arrays:
        return dict(arrays)


class MetricDepthEstimator:
    """Keep model dependencies and checkpoint memory in one dedicated worker."""

    def __init__(
        self,
        source,
        *,
        python=None,
        repository_root=None,
        model_path=None,
        device="cuda",
        preset="depthpro2-h",
        process_res=504,
        fuse_views=False,
        joint_views=False,
        calibrate_scale=False,
    ):
        if source not in {"da3", "depth_pro_2"}:
            raise ValueError(f"Unknown predicted depth source {source!r}")
        self.fuse_views = fuse_views
        env = os.environ.copy()
        if repository_root:
            env["PYTHONPATH"] = os.pathsep.join(
                filter(None, [str(Path(repository_root).resolve() / "src"), env.get("PYTHONPATH")])
            )
        argv = [
            python or sys.executable,
            str(Path(__file__).resolve()),
            source,
            device,
            "--preset",
            preset,
            "--process-res",
            str(process_res),
        ]
        if calibrate_scale:
            argv.append("--calibrate-scale")
        if joint_views:
            if source != "depth_pro_2":
                raise ValueError("joint_views selects the experimental Apple cross-camera mode")
            argv.append("--joint-views")
        if model_path:
            argv.extend(["--model-path", str(model_path)])
        self.process = subprocess.Popen(
            argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        atexit.register(self.close)

    def estimate_views(self, images, intrinsics, world_from_camera):
        images = [np.asarray(image) for image in images]
        k = np.asarray(intrinsics, dtype=np.float64)
        poses = np.asarray(world_from_camera, dtype=np.float64)
        n = len(images)
        if n == 0 or k.shape != (n, 3, 3) or poses.shape != (n, 4, 4):
            raise ValueError("Each RGB view requires one 3x3 K and one 4x4 optical camera pose")
        if not (
            np.isfinite(k).all()
            and np.isfinite(poses).all()
            and (k[:, 0, 0] > 0).all()
            and (k[:, 1, 1] > 0).all()
        ):
            raise ValueError("Camera calibration must be finite, with positive focal lengths")
        if any(im.dtype != np.uint8 or im.ndim != 3 or im.shape[2] != 3 for im in images):
            raise ValueError("Expected native-resolution HxWx3 uint8 RGB views")
        _write_arrays(
            self.process.stdin,
            k=k,
            poses=poses,
            **{f"rgb{i}": image for i, image in enumerate(images)},
        )
        result = _read_arrays(self.process.stdout)
        if result is None:
            raise RuntimeError(f"Depth worker exited ({self.process.wait()}). See its stderr.")
        depths = [result[f"depth{i}"] for i in range(n)]
        if any(d.shape != im.shape[:2] for d, im in zip(depths, images, strict=True)):
            raise ValueError("Model returned an unexpected depth map resolution")
        return fuse_depth_views(depths, k, poses) if self.fuse_views else depths

    def close(self):
        if self.process is not None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.process = None
            atexit.unregister(self.close)


def _worker():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["depth_pro_2", "da3"])
    parser.add_argument("device")
    parser.add_argument("--preset", required=True)
    parser.add_argument("--process-res", required=True, type=int)
    parser.add_argument("--model-path")
    parser.add_argument("--joint-views", action="store_true")
    parser.add_argument("--calibrate-scale", action="store_true")
    args = parser.parse_args()
    # Keep native libraries' stdout diagnostics out of the binary protocol.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    with contextlib.redirect_stdout(sys.stderr):
        import torch

        torch.set_num_threads(min(4, max(1, (os.cpu_count() or 1) // 4)))
        if args.source == "depth_pro_2":
            from depth_pro_2.model import PRESETS, create_model_and_transforms

            config = PRESETS[args.preset]
            if args.model_path and Path(args.model_path).is_dir():
                config = replace(
                    config, checkpoint_uri=None, repo_id=args.model_path, subfolder=None
                )
            else:
                config = replace(
                    config,
                    checkpoint_uri=args.model_path or config.checkpoint_uri,
                    fov_checkpoint_uri=None,
                )
            model, transform = create_model_and_transforms(config, device=args.device)
        else:
            import cv2
            from depth_anything_3.api import DepthAnything3

            gpu = torch.device(args.device)
            if gpu.type == "cuda":
                torch.cuda.set_device(gpu.index if gpu.index is not None else torch.cuda.current_device())
            model = (
                DepthAnything3.from_pretrained(
                    args.model_path or "depth-anything/DA3NESTED-GIANT-LARGE-1.1",
                    revision="b2359bdf726fb44ef62acca04d629dcf158053e7",
                )
                .eval()
            )
            if model.model_name != "da3nested-giant-large":
                raise ValueError("Calibrated DA3 baseline requires DA3NESTED-GIANT-LARGE")
            if gpu.type == "cuda":
                # Keep geometry heads and norms in FP32; DA3 autocasts backbone layers.
                for backbone in (model.model.da3.backbone, model.model.da3_metric.backbone):
                    for layer in backbone.modules():
                        if isinstance(layer, (torch.nn.Linear, torch.nn.Conv2d)):
                            layer.to(dtype=torch.bfloat16)
            model.to(gpu)

        while (request := _read_arrays(sys.stdin.buffer)) is not None:
            k = request["k"]
            images = [request[f"rgb{i}"] for i in range(len(k))]
            if args.joint_views:
                # Use cross-frame attention, then apply each physical camera's own focal length.
                with torch.inference_mode():
                    frames = torch.stack([transform(image) for image in images])
                    inverse = model.predict_inverse_depth(frames)
                    fx = torch.as_tensor(k[:, 0, 0], dtype=inverse.dtype, device=inverse.device)
                    depths = (fx[:, None, None] / (frames.shape[-1] * inverse)).cpu().numpy()
            elif args.source == "depth_pro_2":
                # Apple assumes one shared focal length for video; each physical camera has its own.
                depths = [
                    model.infer(transform(image), f_px=float(matrix[0, 0]))["depth"]
                    .float()
                    .cpu()
                    .numpy()
                    for image, matrix in zip(images, k, strict=True)
                ]
            else:
                torch.manual_seed(0)
                np.random.seed(0)
                prediction = model.inference(
                    images,
                    intrinsics=k.astype(np.float32),
                    extrinsics=np.linalg.inv(request["poses"]),
                    process_res=args.process_res,
                    process_res_method="upper_bound_resize",
                )
                if not prediction.is_metric:
                    raise ValueError("DA3 returned non-metric depth")
                depths = [
                    cv2.resize(d, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)
                    for d, im in zip(prediction.depth, images, strict=True)
                ]
            if args.calibrate_scale:
                # This worker runs as a script in its dedicated model environment.
                from depth_scale import calibrate_depth_scales

                depths, evidence = calibrate_depth_scales(images, k, request["poses"], depths)
                print(f"Calibrated RGB scale evidence: {evidence}", file=sys.stderr, flush=True)
            _write_arrays(
                protocol,
                **{f"depth{i}": d.astype(np.float32, copy=False) for i, d in enumerate(depths)},
            )


if __name__ == "__main__":
    _worker()
