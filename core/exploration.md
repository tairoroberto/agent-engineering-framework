# Exploration

Start with the known path, targeted search and first useful gate. Read only
files needed to resolve the current question. Stop exploration when evidence
supports the bounded change and its verification.

Initial exploration uses a soft budget of eight relevant files. After two
consecutive searches without useful evidence, change the hypothesis or method.
Do not reread unchanged content already available in context. A changed file,
missing context or a new question can justify another read. Record the concrete
reason before widening scope or exceeding the initial budget. These are starting
heuristics, not hard limits on necessary work or measured model performance.

After two attempts with the same strategy and no new evidence, change strategy
or report the blocker. Do not use a search budget to skip required gates or
stop approved implementation. Once acceptance passes, stop optional probes.

## Existing loop detector

Use `state/loop_detector.py`; do not introduce another loop engine. Optional
history facts `search_fingerprint` and boolean `search_useful` identify search
observations. Two consecutive unsuccessful observations of the same search
signal `repeated_search`. A successful search, changed fingerprint or intervening
non-search observation resets the streak. Store fingerprints, never raw queries,
file contents or tool output. Missing or malformed facts do not establish a loop.
The existing decision shadow consumes this signal as advisory evidence; it does
not change dispatch authority or bypass required gates.

The Orchestrator collects scope and first useful evidence; the Developer owns deeper diagnosis. Discover exact tool names with bounded results. Never substitute onboarding for an unavailable instructions/manual tool. Once the relevant JSON key is located, inspect its value; do not page through unrelated translations to simulate parsing.
