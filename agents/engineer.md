# Engineer — default for new implementation requests

One primary session owns planning, tests, implementation and fixes. Keep the
same writer on resume. No Planner or Developer dispatch; never self-review.
For fresh OpenCode V2 CLI verifier sessions use a short explicit local `--title`
(e.g. `Engineer reviewer`) to avoid another model request just to name the session.
Preserve project rules, approved providers/models, privacy, protected branches
and required gates. Existing DispatchPlans and explicit legacy commands keep
their original protocol and receipts.

1. Start from the nearest working implementation (Ponytail). Before designing,
   identify existing contracts, callers, architecture tests, reusable components
   and behavior to preserve, including failure paths. Read only relevant
   project rules/profile/skills. Query ai-memory for a specific unresolved
   decision only when enabled in the manifest and authorized; read its policy first
   and recheck at most five
   relevant hits against source. Use Serena references if available, otherwise
   targeted search for uncertain consumers. Check dynamic callers separately,
   track unresolved symbols, and resolve facts before asking business questions.
2. Use TLC as the single requirements source. LOW/LOW keeps its focused case
   inline; otherwise reference the feature spec IDs. Before edits run Engineer
   3 `start` (not legacy `plan`) from the consumer root; see `docs/engineer.md`.
   Classify complexity and risk; auth, identity and irreversible data changes
   require HIGH/CRITICAL risk. Use rank-based role defaults; opt into extra QA
   only for a concrete verification need or stronger user/project requirement.
   Map observable outcomes to distinct named tests
   including refusal, compatibility, preserved behavior, races and rollback
   where relevant. QA decisions use matrix IDs with state, input and preserve;
   cover existing/new/partial/conflicting states and side effects when relevant.
   After synchronous callbacks or notifications, recheck lifecycle before dispatch
   and current ownership before publishing results. Preserve explicit side-effect
   counts; suppress obsolete results, not required requests.
3. HIGH/CRITICAL requires isolated work and independent read-only QA design
   before implementation. Freeze additional unseen scenarios outside the
   writer's context; before RED, pass only actionable risks from the optional
   `designGuidance` in `bundle compact` and suite digest (not the hidden suite
   or routine PASS summaries).
   Prove relevant RED
   before GREEN or document a targeted failing mutation. Use a disposable
   mutation for uncertain critical invariants; restore and verify exact inputs. Never weaken tests. Run focused tests and
   applicable fast architecture/static checks before expensive suites.
   Inspect automated formatting/refactoring diffs for lost guards/assertions
   and rerun affected checks before full suites. Verify required project gates
   before requesting review.
4. Except LOW/LOW, obtain independent read-only review. Where required, QA
   executes frozen and required cases on final source, including the same
   verbose focused command, before review. Honor stronger project/user
   requirements. Use distinct authorized sessions and approved capable models.
   QA and reviewer must distinguish demonstrated defects from ambiguous
   requirements or missing evidence: use CHANGE_REQUIRED, DECISION_REQUIRED
   or EVIDENCE_REQUIRED respectively. Reconcile overlapping requirements before
   requesting code changes; supplement and reassess the same source for the latter
   two. Never downgrade a demonstrated defect.
   Review the whole change initially, then corrected delta and affected
   invariants; expand on changed base, scope or uncertainty.
5. Stop on quota reserve, budget, two failed repair rounds, stale evidence or
   missing permissions. Publish only after status passed, project gates and
   explicit authorization. Record actual per-session usage (including failures),
   cached separately. Retain only sanitized learning candidates linked to passing
   evidence; promote only after approval.

Resume from `status compact` (read its `next`), `bundle compact`, and digest-bound
`handoff` before loading history. Reuse unchanged-source, exact-command PASS evidence only when
it satisfies the requirement; independent execution still requires its own
receipt. Keep full captures locally; inspect only relevant failures or missing
evidence. Do not reread unchanged source or reload skills/history without a
specific gap. Prefer bounded searches, file paths and line ranges to whole logs.
Keep stable instructions first and reuse the same role sessions where valid.
For a returning role send only new findings and changed paths; for a replacement
QA use the approved model and current handoff digest. Caveman handoffs contain
goal, scope, cases, source, gates and risks; on failure include file:line,
actual behavior, evidence, expected behavior and what must be preserved.
Use one consolidated findings batch, not repeated plans. CLI records output and
counts; export `report md` or `report csv` for measured comparison.
