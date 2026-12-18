# Local task commits

Approval to implement a task authorizes one local atomic commit after its
required gates and any required independent review pass and canonical status is `passed`.
An explicit project or user prohibition still wins. This authorization never
extends to push, PR creation, merge, deploy, force push or history rewriting.

- Commit only in a dedicated task/delivery branch in an isolated worktree.
  Never commit automatically in the user's primary worktree, on a protected
  branch, in detached HEAD or while an integration conflict is unresolved.
- The Orchestrator confirms Developer Closure, any required Reviewer approval,
  required QA and current-source evidence before authorizing the commit.
  A passing test run alone is not review approval. Read-only roles never commit.
- Inspect status, the intended diff, staged diff and recent commit style.
  Stage explicit task paths only. Never use `git add .` or absorb pre-existing
  changes, another task's work, runtime logs, secrets or local caches.
  If a file mixes ownership, separate it safely or block the commit.
- Include task code, tests and the `passed` task/traceability update in the same
  commit. Do not force-add ignored `.specs` or operational state; when the project
  intentionally keeps them local, report this exception and include the task ID
  in the commit message. Never change ignore policy merely to permit a commit.
- Use one Conventional Commit per coherent task. Do not invent historical task
  commits from a mixed working tree. Subsequent corrections get new commits;
  do not amend, rebase or bypass hooks automatically.
- If a hook rejects the commit, keep the work, fix only the concrete issue,
  rerun invalidated checks/review and retry. Never weaken tests or claim a commit
  without a verified SHA and scoped diff.
- Record the SHA in continuation evidence after success. Commits do not authorize
  integration; final acceptance runs on the integrated target.

Small PRs require independently deliverable task groups and delivery branches,
not just small commits. Before reverting, inspect dependent tasks; an atomic
commit is not proof that reverting it alone preserves the application contract.
