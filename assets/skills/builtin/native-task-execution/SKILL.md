---
name: native-task-execution
description: Review sandbox actions and transfer validated candidates to the current RoboDojo source.
---

# Native Task Execution

When the session requires separate manipulation subtasks, pass one `action_kind` to the sandbox motion and its named-subgoal review. Approach the target and obtain the close-up in a separate move. Send grasp, place, and pour individually. After each transfer, observe the source and verify the effect before transport, withdrawal, or another manipulation. A failed or unclear sandbox effect calls for a failed review, a sandbox reset and a fresh trial.

For handoffs, identify the same reconstructed object, giving arm and receiving arm throughout. Send `handoff_receive` with the giver holding steady. Check the receiver's grip in a fresh source observation, then send `handoff_release` to open the giver. If the receiver failed to grip, send `handoff_abort` to reopen the receiver while the giver retains the object. Withdraw in a separate move.

For fitting a key or tube, engage the target, inspect the contact, and insert in a separate segment. Use an independent `extract` segment to pull out and a `fasten` segment to rotate an engaged tool. Specify the active arm, reconstructed target key and world-frame axis. Inspect the depth of engagement or the effect of the rotation before releasing the tool.

Transfer an action segment only after sandbox validation. Use `robo.rsi.scene('review', ...)` with the sandbox observation identity, scope, measurements and evidence, then `export_candidate` and `execute_candidate` with its returned candidate ID. Inspect `robo.rsi.capabilities()` for required arguments. Each source action consumes an official task step; monitor remaining steps and plan efficient dual-arm actions where safe. Observe the source afterward and update the scene when necessary. A reviewed simulation candidate does not establish real-hardware safety.
