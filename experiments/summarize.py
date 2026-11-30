"""Print the paper's native outcomes and paired motion statistics from the frozen CSVs.

Run `python experiments/summarize.py` from the StageCraft root. All four
capabilities have equal macro weight. Planned weights apply to the 46 observed
outcomes. Agent-as-Policy comparisons use shared successes matched by task,
layout and seed.
"""

import csv
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import mean, median

DATA = Path(__file__).resolve().parent / "robodojo_results"
DIMENSIONS = ("Generalization", "Precision", "Long-Horizon", "Memory")


def read_rows(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def display(value, places=2):
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def print_outcomes(title, rows):
    wins = sum(int(row["success"]) for row in rows)
    partial = sum(row["success"] == "0" and Decimal(row["score"]) > 0 for row in rows)
    rate = Decimal(100 * wins) / len(rows)
    score = mean(Decimal(row["score"]) for row in rows)
    print(
        f"{title:<16} {len(rows):>4} {wins:>6} {partial:>7} {len(rows) - wins - partial:>4}"
        f" {display(rate):>8} {display(score):>8}"
    )
    return rate, score


def paired_records(name, trials, expected_count):
    records = read_rows(name)
    keys = [(row["task"], row["layout"], row["seed"]) for row in records]
    if len(keys) != expected_count or len(set(keys)) != expected_count:
        raise ValueError(f"Expected {expected_count} distinct matched episodes in {name}")
    for key, row in zip(keys, records, strict=True):
        if key not in trials or trials[key]["success"] != "1":
            raise ValueError(f"Missing StageCraft success for {key} in {name}")
        if row["stagecraft_success"] != "1" or row["agent_as_policy_success"] != "1":
            raise ValueError(f"Expected a shared success for {key} in {name}")
    return records


def main():
    rows = read_rows("stagecraft_trials.csv")
    trials = {(r["task"], r["scene"], r["seed"]): r for r in rows}
    if len(rows) != 46 or len(trials) != len(rows):
        raise ValueError("The paper ledger requires 46 distinct task, layout and seed identities")

    print("Capability       Runs Solved Partial Zero     SR %    Score")
    groups = [print_outcomes(d, [r for r in rows if r["dimension"] == d]) for d in DIMENSIONS]
    print_outcomes("All entries", rows)
    macro_sr, macro_score = map(mean, zip(*groups, strict=True))
    print(f"Capability macro: SR {display(macro_sr)}%, score {display(macro_score)}/100")
    weight_sum = sum(int(r["weight"]) for r in rows)
    weighted_sr = (
        sum(Decimal(100 * int(r["weight"]) * int(r["success"])) for r in rows) / weight_sum
    )
    weighted_score = sum(int(r["weight"]) * Decimal(r["score"]) for r in rows) / weight_sum
    print(
        f"Planned-frequency estimate (weight sum {weight_sum}): "
        f"SR {display(weighted_sr)}%, score {display(weighted_score)}/100"
    )
    for key in ("native_steps", "sandbox_steps"):
        print(f"{key}: {sum(int(r[key]) for r in rows):,}")
    for label, value in (("success", "1"), ("failure", "0")):
        minutes = median(float(r["elapsed_s"]) for r in rows if r["success"] == value) / 60
        print(f"Median {label} duration: {minutes:.1f} min")

    moves = paired_records("paired_motion_commands.csv", trials, 17)
    print(f"Command means across {len(moves)} shared successes (StageCraft / Agent-as-Policy)")
    for title, ours, reference in (
        (
            "Native dispatches / primitive commands",
            "stagecraft_execute_candidate_calls",
            "agent_as_policy_run_action_commands",
        ),
        (
            "Arm-movement commands",
            "stagecraft_move_kind_calls",
            "agent_as_policy_run_arm_move_commands",
        ),
    ):
        a = mean(int(r[ours]) for r in moves)
        b = mean(int(r[reference]) for r in moves)
        print(f"  {title}: {a:.1f} / {b:.1f}")
    memory = paired_records("paired_native_steps.csv", trials, 4)
    expected_memory = {
        r["task"] for r in moves if trials[r["task"], r["layout"], r["seed"]]["dimension"] == "Memory"
    }
    if {r["task"] for r in memory} != expected_memory:
        raise ValueError("The step comparison must cover the jointly solved Memory episodes")
    a = mean(int(r["stagecraft_native_steps"]) for r in memory)
    b = mean(int(r["agent_as_policy_native_steps"]) for r in memory)
    print(f"Native control steps across {len(memory)} shared Memory successes: {a:g} / {b:g}")


if __name__ == "__main__":
    main()
