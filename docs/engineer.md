# Engineer 1.10

Use the primary agent or OpenCode `/engineer`. Explicit `/feature`, `/continue`
and prior DispatchPlans keep the legacy workflow. Invoke from the Git root
on macOS/Linux with Python 3.10+. Use one isolated worktree for risky changes.

    E=.agent-managed/agent-engineering-framework/state/engineer.py
    python3 "$E" ID plan < /tmp/plan.json
    python3 "$E" ID status
    python3 "$E" ID capture python3 -m unittest -v > /tmp/red.json
    python3 "$E" ID capture python3 -m unittest -v > /tmp/green.json
    python3 "$E" ID record < /tmp/event.json

Plan once with lowercase complexity and risk (low/medium/high/critical).
Use real approved model IDs and the TLC acceptance IDs. Set review or qa
true to strengthen the default. Example for a high-risk change:

```json
{"complexity":"medium","risk":"high","models":{"engineer":"sol","reviewer":"terra","qa":"luna"},"cases":{"AC1":"test_login","negative":"test_conflict","regression":"test_legacy"}}
```

Record design before changes for QA, then tests, reviewer and QA as required.
Use the source hash returned by status. Stage the owned files before final
verification. Changing the index or files invalidates results. Keep all logs
outside the checkout. Use the same focused command before and after the fix.
Use exact case names visible in verbose GREEN output. The RED capture exits nonzero. Inspect the actual failure. Include project
gates and case results in the external evidence package.

```json
{"stage":"tests","session":"writer-id","model":"sol","source":"HASH","tokens":1900,"cached":500,"result":"pass","evidence":"/tmp/green.json","redOrMutation":"/tmp/red.json","failure":"AssertionError","verified":{"AC1":"test_login","negative":"test_conflict","regression":"test_legacy"}}
```

Other stages use the same first eight fields. Independent JSON reports include stage, findings,
session, model, source and result (pass/fail). Design and QA include suite
(SHA256 of frozen files) and QA repeats verified. For usage-only deltas use
stage usage with role and a unique log. Track uncached input + output +
separately reported reasoning once in tokens. Never substitute zero for
unknown usage. Default uncached stop thresholds by maximum level are 30k,
150k, 650k and 1M. Override budget at plan time based on measured work.
Check provider quota independently. Stop at the earlier limit.

Status exits zero only for a passing local ledger. This is a cooperative
workflow. Receipts are operator-supplied, not authenticated provider data.
Verify native session identities, test names and project gates independently.
A failed review requires a new revision and revalidation. Keep evidence local.

For native cumulative counters omit tokens and cached. Supply
`"meter":"opencode","startedMs":<timestamp inside the idle session>`
or `"meter":"codex","jsonl":"<cumulative Codex exec JSONL>"`.
Use a fresh session per delivery. Repeated imports deduct prior session usage.
