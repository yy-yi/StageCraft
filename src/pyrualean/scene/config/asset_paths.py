"""Canonical project locations for robots, reusable skills and authored scenes."""

from pathlib import Path


def builtin_skill_root(repository: Path | None = None) -> Path:
    root = Path(repository) if repository is not None else Path(__file__).resolve().parents[4]
    return root / "assets/skills/builtin"


def episode_scene_roots(config: dict, run_time: str) -> dict[str, Path]:
    """Always save new geometry under this attempt; widen discovery only on request."""
    root = Path(config["scene_asset_pool_root"]) / run_time
    catalog = Path(config["scene_asset_catalog_root"]) if config.get("reuse_prior_experience") else root
    return {"scene_asset_pool_root": root, "scene_asset_catalog_root": catalog}


def task_asset_paths(
    repository: Path, benchmark: str, task: str, seed: int | None = None
) -> dict[str, Path]:
    root = Path(repository) / "assets"
    scene_catalog_root = root / "scenes" / benchmark
    scene_task = task
    if benchmark == "RoboDojo":
        if not task.startswith("robodojo-"):
            scene_task = f"robodojo-{task.lower().replace('_', '-')}-i00-standard"
        seed_dir = f"seed_{seed}" if seed is not None else "seed_unknown"
        scene_task = str(Path(scene_task) / seed_dir)
    return {"skill_pool_root": root / "skills" / benchmark,
            "scene_asset_catalog_root": scene_catalog_root,
            "scene_asset_pool_root": scene_catalog_root / scene_task}


def set_asset_pool_defaults(config: dict, repository: Path, benchmark: str, task: str,
                            seed: int | None = None) -> None:
    """Fill fresh-run defaults; explicit resume pools retain their existing state."""
    for key, path in task_asset_paths(repository, benchmark, task, seed).items():
        config[key] = config.get(key) or str(path)
