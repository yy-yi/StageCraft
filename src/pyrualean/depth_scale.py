"""Correct a predicted depth scale with points triangulated from calibrated RGB only."""

from itertools import combinations

import numpy as np


def _pair_anchors(features, k, poses, a, b):
    """Mutual SIFT matches constrained by known epipolar geometry and reprojection."""
    import cv2

    uv_a, desc_a = features[a]
    uv_b, desc_b = features[b]
    relative = np.linalg.inv(poses[b]) @ poses[a]
    if desc_a is None or desc_b is None or np.linalg.norm(relative[:3, 3]) < 1e-6:
        return []
    x, y, z = relative[:3, 3]
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    fundamental = np.linalg.inv(k[b]).T @ skew @ relative[:3, :3] @ np.linalg.inv(k[a])
    lines_b, lines_a = uv_a @ fundamental.T, uv_b @ fundamental
    error = np.abs(lines_b @ uv_b.T)
    # Admit keypoint localization uncertainty of two pixels in either camera.
    mask = np.uint8(
        error
        <= 2
        * np.minimum(
            np.linalg.norm(lines_b[:, :2], axis=1)[:, None],
            np.linalg.norm(lines_a[:, :2], axis=1)[None, :],
        )
    )
    matcher = cv2.BFMatcher(cv2.NORM_L2)

    def matches(first, second, allowed):
        pairs = matcher.knnMatch(first, second, k=2, mask=np.ascontiguousarray(allowed))
        return {
            pair[0].queryIdx: pair[0].trainIdx
            for pair in pairs
            if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance
        }

    forward = matches(desc_a, desc_b, mask)
    reverse = matches(desc_b, desc_a, mask.T)
    indices = [(i, j) for i, j in forward.items() if reverse.get(j) == i]
    if not indices:
        return []
    i, j = np.array(indices).T
    u, v = uv_a[i, :2], uv_b[j, :2]
    p_a = k[a] @ np.eye(3, 4)
    p_b = k[b] @ relative[:3]
    points = cv2.triangulatePoints(p_a, p_b, u.T, v.T)
    valid = np.abs(points[3]) > 1e-12
    xyz = points[:3, valid] / points[3, valid]
    xyz_b = relative[:3, :3] @ xyz + relative[:3, 3:4]
    good = (xyz[2] > 0) & (xyz_b[2] > 0)
    ray_b = relative[:3, :3].T @ xyz_b
    denom = np.linalg.norm(xyz, axis=0) * np.linalg.norm(ray_b, axis=0)
    good &= np.abs(np.sum(xyz * ray_b, axis=0)) < np.cos(np.deg2rad(3)) * denom
    result = []
    for pts, matrix, pixels in ((xyz, k[a], u[valid]), (xyz_b, k[b], v[valid])):
        projected = matrix @ pts
        reprojection = projected[:2] / np.where(projected[2] > 0, projected[2], np.nan)
        good &= np.linalg.norm(reprojection.T - pixels, axis=1) <= 1
        result.append((pixels, pts[2]))
    return [
        (camera, uv[good], depth[good]) for camera, (uv, depth) in zip((a, b), result, strict=True)
    ]


def calibrate_depth_scales(images, intrinsics, world_from_camera, predicted_depths):
    """Return scaled depth and per-camera support; reject weak or concentrated anchors."""
    import cv2

    sift = cv2.SIFT_create(nfeatures=1500)
    features = []
    for image in images:
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        keypoints, descriptors = sift.detectAndCompute(gray, None)
        uv = np.array([[*p.pt, 1] for p in keypoints], dtype=np.float64)
        features.append((uv, descriptors))
    anchors = [[] for _ in images]
    for a, b in combinations(range(len(images)), 2):
        for cam, uv, depth in _pair_anchors(features, intrinsics, world_from_camera, a, b):
            anchors[cam].extend(zip(uv, depth, strict=True))

    diagnostics, scaled = [], []
    for candidates, prediction in zip(anchors, predicted_depths, strict=True):
        height, width = prediction.shape
        samples = {}
        for uv, metric_z in candidates:
            u, v = np.rint(uv).astype(int)
            if not (1 <= u < width - 1 and 1 <= v < height - 1):
                continue
            patch = prediction[v - 1 : v + 2, u - 1 : u + 2]
            if not (
                np.isfinite(patch).all() and patch.min() > 0 and patch.max() < 1.1 * patch.min()
            ):
                continue
            samples.setdefault((u, v), []).append(np.log(metric_z / prediction[v, u]))

        scale, support, cells = 1.0, 0, 0
        if samples:
            pixels = np.asarray(list(samples))
            logs = np.asarray([np.median(values) for values in samples.values()])
            median = np.median(logs)
            # Multiplicative agreement and area coverage prevent a single edge driving a view.
            agree = np.abs(logs - median) <= np.log(1.10)
            support = int(agree.sum())
            cells = len(np.unique(pixels[agree] * 4 // [width, height], axis=0))
            if support >= max(8, len(samples) * 2 / 3) and cells >= 4:
                scale = float(np.exp(np.median(logs[agree])))
        scaled.append((prediction * scale).astype(np.float32, copy=False))
        diagnostics.append(dict(scale=scale, samples=len(samples), inliers=support, cells=cells))
    return scaled, diagnostics
