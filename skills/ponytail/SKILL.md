---
name: ponytail
description: Choose the smallest complete change for a plan, specification, feature, fix, or review by reusing the project's working patterns.
---

# Ponytail

1. Find the closest working flow before designing. Inspect only its callers,
   contracts, and tests that the change could affect.
2. Specify the observable result and its acceptance checks. Keep the plan
   proportional to risk; don't invent stages for hypothetical needs.
3. Prefer extending existing code. Add a file, abstraction, dependency, or
   workflow only when the existing pattern cannot meet a concrete requirement.
   Explain that requirement briefly in the existing plan or review.
4. Verify the behavior with the smallest relevant check, plus checks the project
   already requires. Simplicity does not override correctness, security, privacy,
   accessibility, compatibility, or project rules. A small diff is not a reason
   to hide an incomplete or unsafe change.

This is a design default, not a new gate. Adapted from the
[Ponytail approach](https://github.com/DietrichGebert/ponytail).
