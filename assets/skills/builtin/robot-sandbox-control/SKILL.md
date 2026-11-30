---
name: robot-sandbox-control
description: Observe and control the resettable reconstructed robot sandbox with the PyRUA RSI interface.
---

# Robot Sandbox Control

After importing a reconstructed scene, use `robo.rsi.robot('info'/'spec'/'observe'/'ik'/'step'/'trajectory', ...)` for the reconstructed robot. Robot actions here affect only the resettable sandbox. Inspect tool results, contact and current rendered observations. Use `robo.rsi.scene('reset')` to discard a failed trial and iterate from the checkpoint, retaining the reasoning from previous attempts. The source environment has a finite official action budget: track `remaining_steps`, count planned targets and reserve actions for the remaining task. Plan dual-arm motion concurrently when collision clearance and task constraints allow. For unloaded, collision-free motion, use a higher speed when appropriate; slow down for contact or carrying. The curobo-sandbox-planning skill documents the `speed_scale` argument and its limits.

Use `robo.rsi.robot('step', qpos=target, steps=N)` with an absolute 14-joint target and 1–300 control ticks, or `robo.rsi.robot('trajectory', actions=targets)` with 1–300 absolute 14-joint targets. Both arms are commanded in the same target; gripper values are normalized. Check the live spec for action order and limits. After each segment use a fresh observation to review its effect before another segment. IK is a query and does not validate collisions.
