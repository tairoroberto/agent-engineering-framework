---
name: diagrams
description: Explain relationships, interactions or state with selective textual Mermaid diagrams.
---

# Diagrams

Load only when a diagram improves understanding or the user requests one.
Use a flowchart for decisions/dependencies, sequenceDiagram for interactions,
stateDiagram-v2 for lifecycle transitions, and erDiagram for entity relations.

Use stable simple node IDs, concise quoted labels and one question per diagram.
Show only source-supported relationships. Label proposals and unknowns explicitly.
Keep credentials, private payloads and irrelevant implementation details out.
Return a fenced `mermaid` block in Markdown. Add only the context needed to read
it; do not duplicate the graph in a long explanation. If the surface cannot render
Mermaid, retain readable source or use a concise text outline. Generation needs
no renderer, remote service or new dependency. Do not claim rendering was checked
unless it was actually checked. Verify nodes and edges against current evidence.
