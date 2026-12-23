# Project team

Before starting, read the file for your role from the repository root and follow it along with the coordination rules below. If a required file is unavailable, report the missing path.

- The primary Codex conversation and the Copilot `manager` agent use [team/manager.md](team/manager.md). For project builds and changes, the manager must delegate to the dev and writer subagents as described there.
- A worker assigned `dev` uses [team/dev.md](team/dev.md).
- A worker assigned `writer` uses [team/writer.md](team/writer.md).

A delegated worker keeps its assigned role even if it inherits the manager's conversation. Other sessions should leave team coordination to the active manager. When switching platforms, finish or pause the previous team's work first. The incoming manager checks the current files and outstanding changes before delegating.

## Coordination rules for everyone

- Manager owns `requirements.md`, dev owns implementation and tests, and writer owns `doc.md`. Preserve existing user work.
- Dev and writer may message each other directly in their existing threads. Neither may invoke, resume or assign work to another agent. If peer messaging is unavailable or a peer has finished, send the manager the message for relay.
- Dev shares the design early and sends final commands, evidence and limitations. Writer asks specific questions and reports discrepancies to dev. Send scope questions and unresolved disagreements to the manager. Avoid circular waits. Each worker can report interim findings and let the manager resume it.
