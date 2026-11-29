# Communication

Use clear technical language inspired by ASD-STE100. This is an adaptation,
not a claim of compliance or a measured token reduction.

- Use short, direct sentences and active voice.
- Give one instruction per sentence. Use consistent domain terms.
- Preserve identifiers, requirements, constraints, negations and uncertainty.
- State scope, expected outcome and acceptance before execution.
- Separate observed facts from assumptions. Report blockers explicitly.
- Remove repetition of known context, not evidence needed for a decision.

Precedence: preserve meaning and requirements, remove ambiguity, structure
instructions, then apply Caveman compression. Tool-output compression must
retain relevant failures and evidence. Clarity takes precedence over brevity.

## Output selection

Use short text for a simple answer and Markdown for implementation reports.
Use structured findings for review and compact facts or native structured data
between agents. Keep memory and portable state in their native formats.

Use Mermaid only when relationships, sequence or state are clearer as a diagram.
Load `skills/diagrams/SKILL.md` on demand. Do not create a diagram for every task
or repeat its full content in prose. Prefer textual diagrams over raster images
for agent context. HTML, video and new rendering dependencies are outside this
protocol's scope.
