# Communication evaluation

Compare the previous protocol and the adapted protocol on the same bounded
engineering tasks, source revision, model/provider, tool permissions and gates.
Include a small fix, a feature, a review and an architecture explanation.
Use an isolated copy per trial. Run multiple trials and report the count and
variation; do not infer token savings from instruction length alone.

Record per trial: task/revision, protocol version, model, outcome, gate results,
files read, searches without useful evidence, tool calls, repeated attempts,
input/output/cache tokens, latency and cost when actually supplied by the harness.
Use null for unavailable metrics. Keep counts and safe fingerprints, not prompts,
transcripts, credentials or raw tool output. Existing Decision Shadow and dispatch
receipts supply available usage facts; do not add a parallel telemetry store.

Compare successful acceptance first, then rework and exploration, then measured
usage. Reject an apparent efficiency gain that loses requirements or correctness.
STE-inspired language is a clarity heuristic, not certified ASD-STE100 compliance.
The initial eight-file/two-attempt budgets require empirical calibration. No model
benchmark or savings claim is established by the regression suite.
