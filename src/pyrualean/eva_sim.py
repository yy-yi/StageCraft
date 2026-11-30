"""EVA-SIM source perception; motion is available only through the RSI review gate."""

from dataclasses import dataclass
from typing import ClassVar

from ._robot import RobotBase
from .robots import RobotAdapter


@dataclass(frozen=True)
class State:
    """Public robot state in the native EVA world, in metres and radians."""

    task: str
    qpos: tuple[float, ...]
    tcp: dict
    step: int
    terminated: bool
    truncated: bool


class EvaRobot(RobotBase):
    """Observe the native YAM robot; use robo.rsi for reconstruction and reviewed execution."""

    NAME: ClassVar[str] = "eva_sim"
    CAMERAS: ClassVar[tuple[str, ...]] = ("cam_high", "cam_left_wrist", "cam_right_wrist")
    IMAGE_ARTIFACTS: ClassVar[dict] = {(name, "high"): name + ".png" for name in CAMERAS}
    ON_MOTION_IMAGES: ClassVar[tuple[str, ...]] = tuple(IMAGE_ARTIFACTS.values())
    ABSENT_MEMBERS: ClassVar[frozenset[str]] = frozenset({"world_map"})
    RESULT_TYPES: ClassVar[tuple] = (State,)

    def _state_from_envelope(self, value):
        return State(value["task"]["language"], tuple(value["qpos"]), value["tcp"],
                     value["control_steps"], value["terminated"], value["truncated"])

    def _summary_dict(self):
        state = self.state()
        return {"step": state.step, "qpos": state.qpos,
                "terminated": state.terminated, "truncated": state.truncated}


ADAPTER = RobotAdapter(
    name="eva_sim", robot_cls=EvaRobot, host="pyrualean.hosts.eva_sim",
    knowledge="eva_sim", blurb="the native dual-arm YAM robot in EVA-SIM v1.2",
    show_examples="`robo.show('cam_high')` or `robo.show('cam_left_wrist')`",
)
