"""Install the separately supplied ARX X5 and D405 USDs from an EVA-RSI checkout.

Use a Python environment with OpenUSD (pxr). An existing identical installation
is accepted; a conflicting file requires an explicit choice by the operator.
"""

import argparse
import shutil
from pathlib import Path

from pxr import Usd, UsdPhysics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eva_rsi_root", type=Path, help="Local EVA-RSI scene backend checkout")
    args = parser.parse_args()
    dest = Path(__file__).resolve().parent / "assets"
    source = args.eva_rsi_root / "assets/robots/arx_x5_dual/assets"
    for name, root in (("ARX.usd", "X5A"), ("d405.usdc", "D405")):
        path = source / name
        if not path.is_file():
            parser.error(f"Missing {path}")
        layer = Usd.Stage.Open(str(path.resolve()))
        if layer.GetDefaultPrim().GetName() != root:
            parser.error(f"Expected default prim {root} in {path}")
        if name == "ARX.usd":
            joints = {prim.GetName() for prim in layer.Traverse() if prim.IsA(UsdPhysics.Joint)}
            if not {f"joint{i}" for i in range(1, 9)}.issubset(joints):
                parser.error("Expected six arm and two finger joints in ARX.usd")
        existing = dest / name
        if existing.exists() and existing.read_bytes() != path.read_bytes():
            parser.error(f"Conflicting installed asset: {existing}")
    for name in ("ARX.usd", "d405.usdc"):
        if not (dest / name).exists():
            shutil.copyfile(source / name, dest / name)
    stage = Usd.Stage.Open(str(dest / "ARX_D405.usda"))
    camera = stage.GetPrimAtPath("/X5A/camera/visuals/d405")
    if stage.GetCompositionErrors() or not (camera and camera.GetChildren()):
        raise RuntimeError("The assembled ARX wrist camera could not be resolved")
    print("ARX X5 and D405 loaded successfully.")


if __name__ == "__main__":
    main()
