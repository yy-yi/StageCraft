"""RoboDojo configuration used for the 46 StageCraft paper trials."""

import os

_base_ = ["../environment.py", "../model/gpt-6-astra.py", "../dashboard.py"]

evaluation = dict(
    architecture="EVA-PyRUA-Curobo-DA3-Calibrated-DirectEEF-Bimanual-Skills-AtomicReview",
    robot="robodojo_xpl",
    suite="arx_x5",
    arm="cells",
    seed=0,
    eval_seed=0,
    tasks=[],
    rsi=dict(
        task_guidance="direct_eef_full",
        local_codex_home=True,
        enable_skill_pool=True,
        enable_task_guidance=True,
        reuse_prior_experience=False,
        enforce_atomic_subtasks=True,
        system_instructions=(
            "The evaluation simulator or physical robot has a finite action-step budget. "
            "Your reconstructed sandbox allows unlimited simulation steps. Sandbox motion does not spend "
            "any of the native action steps. Use the sandbox to reason through the task, test alternatives, "
            "and refine the trajectory. Once you have validated it, submit the reviewed trajectory for execution. "
            "Before the first movement, read and record the initial joint positions and end-effector pose "
            "separately for the left and right arms. For each task goal, decide which arm manipulates the "
            "object and whether the other arm can help by supporting it or taking a handoff. "
            "When moving together is safe and saves time, plan a synchronized trajectory and move both arms "
            "in the same control steps. Keep their paths clear of each other. "
            "Before each grasp, pour, or placement, use a reviewed approach to bring a wrist camera to a "
            "collision-free viewpoint near the target. Take the same approach for a handoff, engagement, "
            "insertion, extraction or screw turn. End that source trajectory at the viewpoint, before "
            "contact or release. Once the wrist reaches that viewpoint, acquire a "
            "fresh close-up from the source scene. Use it with the available camera data to update the "
            "sizes, positions, and orientations of the target, container, and nearby obstacles in the "
            "reconstructed scene. Replan and validate the manipulation in the updated scene before executing "
            "it as a separate trajectory. End that segment at the first observable task effect. Check the "
            "source object state there before committing to a follow-up release, withdrawal, or new target. "
            "Inspect the sandbox object's response as well as the arm pose: "
            "for example, check that the object follows the gripper, that a placement stays supported "
            "after release, or that the pour reaches the container. If the motion is implausible, contact "
            "is wrong, or the intended effect is unclear, review it with passed=False and call "
            "robo.rsi.scene('reset') to restore the sandbox checkpoint. Correct the model or trajectory "
            "and retry in the sandbox. Only export and send a new candidate after observing and verifying "
            "the intended physical effect. Reserve enough native steps to return both arms to their starting poses. "
            "After handling the objects, return each arm and check its joint positions and end-effector pose "
            "against that arm's recorded values. When the entire return path is clear and within joint and speed limits, "
            "use a quicker return to leave more steps for the task itself."
        ),
        depth_estimation=dict(
            source="da3",
            python=os.environ.get("STAGECRAFT_DA3_PYTHON", ""),
            repository_root=os.environ.get("STAGECRAFT_DA3_ROOT", ""),
            model_path=os.environ.get("STAGECRAFT_DA3_MODEL", ""),
            device="cuda",
            process_res=504,
            joint_views=False,
            calibrate_scale=False,
            fuse_views=False,
        ),
        camera_geometry=dict(intrinsics=True, extrinsics=True, depth=True),
        sandbox_camera_geometry=dict(intrinsics=True, extrinsics=True, depth=False),
        camera=dict(source="evaluation", name="cam_head"),
        simulation_step_budget=None,
        control_hz=25.0,
        physics_hz=250.0,
        sandbox_engine="isaac",
        start_timeout_s=600,
    ),
)
