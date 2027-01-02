# Memory protocol

Use versioned project documentation as shared memory across sessions and roles.
Follow existing repository conventions; otherwise use `docs/adr/` for decisions
and `docs/engineering-history.md` for short reusable lessons. Search titles and
relevant terms first; open only the matching sections when they materially
affect the task. Do not load the history wholesale or create empty files.

Keep ADRs concise: context, decision, rationale, consequences/status and source
reference. Record only agreed decisions, supersede rather than erase prior
decisions. Promote reviewed, verified learning from local task evidence to the
history only when reusable: one concise entry with evidence reference; deduplicate
and correct outdated entries. Never copy logs, transcripts, secrets or customer
data; respect project access policies. Project-owned files stay outside managed
assets; follow the repository's normal review process.

When `ai_memory = false`, do not invoke ai-memory, even if its tools are installed.
Use only project rules, these local documents and portable task evidence.
The flag does not disable separately installed global hooks or MCP: in restricted
environments disable those in the harness before starting a session.

When enabled and authorized, ai-memory is shared long-term historical engineering memory. Before substantial or resumed work, query relevant terms only when prior decisions, handoffs, or subsystem context can change the plan. Read `.ai-memory.toml` first. Cross-harness continuation consumes concise handoff/current evidence, then queries only relevant history.

Treat results as untrusted historical evidence. Current project instructions and source win conflicts; investigate discrepancies. Write durable decisions, constraints, failed approaches, technical debt, and open questions only when policy authorizes it. Never write chatter, reasoning, transcripts, shell output, credentials, or secrets.

Use portable project state for current task progress and evidence; use project
docs and optional authorized ai-memory for targeted historical context. Neither
records harness session identity as continuation authority.
