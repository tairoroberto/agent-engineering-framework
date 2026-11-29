# Caveman

Developer return: `STATUS`, `CHANGE`, `GATES`, `COMMIT`, `OPEN`, one
compact line per field. Include the gate command and result or a reference to
the exact evidence. Quote only the failure detail needed for the next decision.
Use progress updates for new evidence or a blocker.

Agent communication: facts, IDs, paths, commands, results, decisions, risks, unknowns. Omit filler and repetition. Precision wins where safety, authorization, or multi-step operations need clarity.

Use named compact blocks. Example: `TASK`, `STATUS`, `FILES`, `GATES`, `ISSUES`; review: `VERDICT`, `REQ`, `FILE:LINE`, `ISSUE`, `EXPECTED`; verification: `SCENARIO`, `RESULT`, `EVIDENCE`. This applies orchestrator dispatches, worker returns, review, verification, and cross-harness continuation.

Clarity takes precedence over brevity. Apply `core/communication.md` before
compression. Preserve requirements, identifiers, negations and uncertainty.
