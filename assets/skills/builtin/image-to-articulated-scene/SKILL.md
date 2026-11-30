---
name: image-to-articulated-scene
description: Build coarse metric and articulated scenes from calibrated public RGB-D and test them in the sandbox.
---

# Image To Articulated Scene

Reconstruct a coarse metric scene from current public RGB-D using the scene-modeling skill. Model only likely contacts and explicitly model task-relevant object joints. Register reconstructed geometry in the observed world frame using camera calibration; use all three camera views where useful. Test the imported scene and articulated motion in the sandbox, compare visual geometry with source observations, and update only what matters to the next action. RGB-D annotation fitting is available via `fit_annotations` when a suitable prior and annotations exist; use `robo.rsi.capabilities()` for its contract.
