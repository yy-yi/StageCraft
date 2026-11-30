"""Separate modelling and execution memories, sharing only public scene/state artifacts."""

from __future__ import annotations

import json
from pathlib import Path

SCENE_OPERATIONS = {
    "actual_observe": {},
    "assess": {"source": "current world_instance_id/frame_id/world_frame", "update_required": "bool",
               "evidence": "nonempty public-observation evidence list"},
    "build_objects": {"objects": "named object list", "base_scene": "optional authored scene JSON path"},
    "fit_annotations": {"annotations": "calibrated RGB-D surface annotations", "prior_scene": "optional scene JSON path"},
    "preview": {"camera": "optional camera name"},
    "import_scene": {},
    "reuse_scene": {"source": "current source identity", "landmark_errors_m": "named measured discrepancies",
                    "evidence": "nonempty evidence list"},
    "pool_list": {"kind": "optional scene or asset; skills use the skill CLI", "query": "optional search text"},
    "pool_show": {"entry_id": "catalog ID"},
    "pool_preview": {"entry_id": "catalog ID"},
    "pool_load": {"entry_id": "catalog ID", "source": "current source identity",
                  "scene_from_pool": "pose dict: position and quaternion_wxyz", "joint_states": "named joint values",
                  "evidence": "current public alignment evidence"},
    "pool_save": {"selector": "scene or named object selector", "description": "asset description",
                  "task_description": "current task description",
                  "analysis": "before native success, asset_ok=true, failure_cause, reason and evidence required"},
    "reset": {},
    "review": {"observation": "current sandbox identity", "scope": "named_subgoal or full_task",
               "subgoal": "required for named_subgoal", "passed": "bool",
               "measurements": "nonempty map of names to finite numbers", "evidence": "nonempty list"},
    "export_candidate": {},
    "execute_candidate": {"candidate_id": "unconsumed candidate ID"},
}
MODELER_OPERATIONS = {"actual_observe", "assess", "build_objects", "fit_annotations", "preview", "import_scene", "reuse_scene",
                      "pool_list", "pool_show", "pool_preview", "pool_load", "pool_save"}
EXECUTOR_OPERATIONS = {"actual_observe", "assess", "reuse_scene", "reset", "review", "export_candidate",
                       "execute_candidate", "pool_list", "pool_show"}
HANDOFF_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "next_role": {"type": "string", "enum": ["modeler", "executor"]},
        "scene_summary": {"type": "string", "maxLength": 3000},
        "requested_changes": {"type": "array", "maxItems": 12,
                              "items": {"type": "string", "maxLength": 600}},
    },
    "required": ["next_role", "scene_summary", "requested_changes"],
}

COMMON_INSTRUCTIONS = """Read the single robot-toolkit skill at {skill} before using tools.
Look up tool contracts and current public state only as needed through that skill.
Share public scene artifacts and handoffs; other-role CLI transcripts remain private.
Return the requested handoff JSON when this role has completed its responsibility.
"""

ROLE_INSTRUCTIONS = {
    "modeler": "Build only enough geometry for the next bounded action segment. Hand the imported/reused scene "
               "to executor as soon as that segment is supported. Include its subgoal, relevant geometry and "
               "uncertainties in scene_summary. Do not execute robot actions.",
    "executor": "Test and review the next bounded subgoal, then transfer a passing segment without waiting for "
                "full-task reconstruction. Use source feedback for the next segment. Request modeler only for "
                "a concrete geometry discrepancy blocking that segment; do not rebuild the scene.",
}


def parse_handoff(message: str | None) -> dict:
    """Validate the native final response before it changes either role's state."""
    if not isinstance(message, str):
        raise TypeError("Handoff must be JSON text")
    handoff = json.loads(message)
    if not isinstance(handoff, dict) or set(handoff) != set(HANDOFF_SCHEMA["required"]):
        raise ValueError("Handoff requires exactly next_role, scene_summary and requested_changes")
    fields = HANDOFF_SCHEMA["properties"]
    if handoff["next_role"] not in fields["next_role"]["enum"]:
        raise ValueError("Handoff next_role must be modeler or executor")
    summary, changes = handoff["scene_summary"], handoff["requested_changes"]
    if not isinstance(summary, str) or len(summary) > fields["scene_summary"]["maxLength"]:
        raise ValueError("Handoff scene_summary must be a string of at most 3000 characters")
    if (not isinstance(changes, list) or len(changes) > fields["requested_changes"]["maxItems"]
            or any(not isinstance(change, str)
                   or len(change) > fields["requested_changes"]["items"]["maxLength"] for change in changes)):
        raise ValueError("Handoff requested_changes must contain at most 12 strings of at most 600 characters")
    return handoff


class RoleContexts:
    """Maintain two native threads and one small public scene handoff."""

    def __init__(self, config: dict, public: Path, session, toolkit: dict):
        self.config, self.public, self.session = config, public, session
        self.toolkit = toolkit
        self.role = "modeler"
        self.session_ids = {"modeler": None, "executor": None}
        self.handoff = {"scene_summary": "", "requested_changes": []}
        self.state_root = Path(config["agent_workspace"]) / ".split_native_state"
        self.outputs = {"modeler": [], "executor": []}
        resume = config.get("resume")
        previous = resume.get("role_contexts") if resume else None
        self.historical_handoff = previous is not None
        if previous is not None:
            self.role = previous["active_role"]
            self.session_ids = dict(previous["native_session_ids"])
            self.state_root = Path(previous["state_root"])
            self.outputs = {role: list(map(Path, paths)) for role, paths in previous["role_output_paths"].items()}
            self.handoff = dict(resume["handoff"])
            if not session.ready:
                self.role = "modeler"

    def instructions(self) -> str:
        text = COMMON_INSTRUCTIONS.format(skill=self.toolkit["skill"]) + "\n" + ROLE_INSTRUCTIONS[self.role]
        if self.historical_handoff and not self.session.ready:
            text += ("\nCoordinator: the historical handoff describes a closed sandbox. Reuse the authored "
                     "model in prior_scene_json, check current public alignment and import it before handing "
                     "off to executor. Update only geometry needed for the next segment.")
        return text

    def state_dir(self) -> Path:
        return self.state_root / self.role

    @property
    def usage_phase(self) -> str:
        return {"modeler": "scene_modeling", "executor": "action_planning"}[self.role]

    def hidden_context_paths(self) -> list[str]:
        other = "executor" if self.role == "modeler" else "modeler"
        paths = [self.state_root / other, *self.outputs[other], *map(Path, self.config["archived_context_paths"])]
        roots = (Path(self.config["agent_workspace"]).resolve(), self.public.resolve())
        # Older run transcripts remain behind the batch mask, outside these writable roots.
        paths = [path.resolve() for path in paths]
        paths = [path for path in paths if any(path != root and path.is_relative_to(root) for root in roots)]
        for path in paths:
            path.mkdir(parents=True, exist_ok=True)
        return [str(path) for path in paths]

    def prompt(self, observation: dict, output: Path) -> str:
        self.outputs[self.role].append(output)
        self.session.actor_role = self.role
        status = self.session.status()
        document = {
            "role": self.role, "task": observation["task"]["instruction"],
            "sandbox_engine": self.config["sandbox_engine"],
            "observation": {key: observation[key] for key in
                            ("world_instance_id", "frame_id", "world_frame", "qpos", "images")},
            "scene": {key: status[key] for key in ("scene_version", "prior_scene_json", "ready_for_planning")},
            "budgets": {key: status[key] for key in ("simulation_steps", "simulation_limit", "actual_steps", "actual_limit")},
            "handoff": self.handoff,
            "historical_handoff": self.historical_handoff,
            "previous_physics_state_restored": False if status["scene_version"] == 0 else None,
        }
        (self.public / "context_handoff.json").write_text(json.dumps(document, indent=2) + "\n")
        (self.public / "role_contexts.json").write_text(json.dumps(self.metadata(), indent=2) + "\n")
        return json.dumps({
            "task": observation["task"]["instruction"], "role": self.role,
            "toolkit_skill": self.toolkit["skill"],
            "source": {key: observation[key] for key in ("world_instance_id", "frame_id", "world_frame")},
            "scene_version": status["scene_version"],
            "handoff_path": str(self.public / "context_handoff.json"),
        })

    def record(self, result: dict) -> None:
        handoff = parse_handoff(result["final_message"]) if result["ok"] else None
        role = self.role
        result["context_role"] = role
        if result["context_reset_required"]:
            self.session_ids[role] = None
        elif result["session_id"]:
            self.session_ids[role] = result["session_id"]
        if result["ok"]:
            self.handoff = handoff
            self.historical_handoff = False
            if role == "modeler" and handoff["next_role"] == "executor" and not self.session.ready:
                self.handoff["requested_changes"] = ["The scene is not imported/reused yet; complete the published import contract."]
            else:
                self.role = handoff["next_role"]
        (self.public / "role_contexts.json").write_text(json.dumps(self.metadata(), indent=2) + "\n")

    def metadata(self) -> dict:
        return {"active_role": self.role, "native_session_ids": self.session_ids,
                "state_root": str(self.state_root), "shared_handoff": str(self.public / "context_handoff.json"),
                "role_output_paths": {role: list(map(str, paths)) for role, paths in self.outputs.items()},
                "shared_provider_budget": True, "raw_role_conversations_shared": False}
