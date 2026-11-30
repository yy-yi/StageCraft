"""ASPIRE-style skill reports and independent reproduction verdicts.

Adapted from ASPIRE iterative-debugging campaign.py / verifier-prompt.md at
fa00f0ef2bc1d91d594b9aa502c22133c9f538f7 (Apache-2.0, NVIDIA 2026).
EVA uses explicit library revisions and five distinct scene cases, not hashes
or unsupported random simulation seeds. Reports are trusted scheduler artifacts;
directory separation is not an operating-system security boundary.
"""

from pathlib import Path
import json
import re


VERDICTS = ("useful", "misleading", "wrong", "not-applicable")
REPRODUCTION_SCOPE = "independent_skill_reproduction"


def validate_report(payload: dict, run: dict, consulted: list[dict]) -> None:
    """Require an evidence-backed grade for every section actually read."""
    if not {"library_revision", "consulted", "proposed_new", "proposed_edits"} <= payload.keys():
        raise ValueError("Skill report requires library_revision, consulted, proposed_new and proposed_edits")
    if payload["library_revision"] != run["library_revision"]:
        raise ValueError("Report library_revision differs from the run snapshot")
    expected = {(row["skill"], row["revision"], row["section"]) for row in consulted}
    actual = set()
    for row in payload["consulted"]:
        key = (row["skill"], row["revision"], row["section"])
        if key in actual or key not in expected:
            raise ValueError("Report has a duplicate or unconsulted skill section")
        actual.add(key)
        if row["verdict"] not in VERDICTS or not row["evidence"].strip():
            raise ValueError("Every consulted skill needs a supported verdict and evidence")
        if row["verdict"] in ("wrong", "misleading") and len(row["evidence"].strip()) < 40:
            raise ValueError("Negative skill grades need at least 40 characters of specific evidence")
    if actual != expected:
        raise ValueError("Report does not grade every consulted skill section")
    for field in ("proposed_new", "proposed_edits"):
        if not isinstance(payload[field], list) or any(not isinstance(x, str) for x in payload[field]):
            raise ValueError(f"{field} must be an explicit list of proposal IDs")
    proposed = payload["proposed_new"] + payload["proposed_edits"]
    if len(proposed) != len(set(proposed)):
        raise ValueError("A proposal may appear only once in a skill report")


def validate_cases(cases: list[dict]) -> None:
    """Require five distinct case identities without imposing simulator seeds."""
    ids = [case["case_id"] for case in cases]
    identities = [(case["task_index"], case["layout_index"], case["seed"]) for case in cases]
    if (len(cases) != 5 or len(set(ids)) != 5 or len(set(identities)) != 5
            or any(not re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in ids)
            or any(type(value) is not int or value < 0 for identity in identities for value in identity)):
        raise ValueError("Independent reproduction requires five distinct scene cases")


def read_attempt(attempt: dict, cases: list[dict], directory: Path) -> dict:
    """Read native truth and retain the exact program and per-case result bytes."""
    program = Path(attempt["program_path"]).resolve(strict=True)
    program.relative_to(directory)
    rows = attempt["cases"]
    if len(rows) != 5 or {row["case_id"] for row in rows} != {case["case_id"] for case in cases}:
        raise ValueError("Every attempt must execute the same program on all five cases")
    expected = {case["case_id"]: case for case in cases}
    results = []
    for row in rows:
        path = Path(row["result_path"]).resolve(strict=True)
        path.relative_to(directory)
        text = path.read_text()
        result = json.loads(text)
        case = expected[row["case_id"]]
        identity = (result["case_id"], result["task_index"], result["layout_index"], result["simulation_seed"])
        if identity != (case["case_id"], case["task_index"], case["layout_index"], case["seed"]):
            raise ValueError("Native result belongs to a different scene case")
        if result["scope"] != REPRODUCTION_SCOPE or result["source"] != "native_simulation":
            raise ValueError("Reproduction needs scoped native simulation results")
        native_path = Path(result["native_result_path"]).resolve(strict=True)
        native_path.relative_to(directory)
        native_text = native_path.read_text()
        native = json.loads(native_text)
        if ((native["task_item_index"], native["layout_index"], native["simulation_seed"])
                != (case["task_index"], case["layout_index"], case["seed"])
                or native["world_instance_id"] != result["native_world_id"]
                or native["task_result"]["success"] is not result["task_result"]["success"]
                or native["evaluation_steps"] != result["evaluation_steps"]):
            raise ValueError("Native result receipt disagrees with the original simulator result")
        passed = (result["evaluation_valid"] is True and result["stop_reason"] == "task_success"
                  and result["task_result"]["success"] is True and result["evaluation_steps"] > 0)
        results.append({"case_id": row["case_id"], "result_path": str(path),
                        "passed": passed, "native_result": text,
                        "native_result_path": str(native_path), "native_source_result": native_text,
                        "native_world_id": native["world_instance_id"]})
    if len({row["native_world_id"] for row in results}) != 5:
        raise ValueError("Five cases require independently created native worlds")
    return {"program_path": str(program), "program": program.read_text(),
            "cases": results, "passes": sum(row["passed"] for row in results)}


def reproduction_verdict(attempts: list[dict], assessment: dict) -> str:
    """Keep task success, entry correctness and compliant reading separate."""
    if assessment["verdict"] not in ("verified", "refuted", "void"):
        raise ValueError("Unknown independent verification verdict")
    if assessment["disposition"] not in ("sound", "defective", "untested"):
        raise ValueError("Unknown proposal disposition")
    if not assessment["evidence"].strip() or type(assessment["reading_compliant"]) is not bool:
        raise ValueError("Verification requires evidence and a reading-compliance declaration")
    if assessment["verdict"] == "void":
        if assessment["disposition"] == "sound":
            raise ValueError("A void verification cannot establish a sound proposal")
        return "void"
    if not assessment["reading_compliant"] or not attempts:
        verdict = "void"
    elif any(attempt["passes"] >= 4 for attempt in attempts):
        verdict = "verified"
    else:
        verdict = "refuted"
    if assessment["verdict"] != verdict:
        raise ValueError("Assessment verdict contradicts native results or reading compliance")
    return verdict
