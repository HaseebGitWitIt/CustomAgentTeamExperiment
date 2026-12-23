# Project team for Codex and GitHub Copilot

Use one manager at a time per working directory. You can keep both tools open and use the second for questions or read-only review.

## Start a project

- **Codex** — Start a new conversation at the repository root. The main conversation acts as manager.
- **GitHub Copilot in VS Code** — Open the repository folder, start a Copilot chat and select `manager` from the agent picker. The dev and writer roles are hidden from the picker and available for delegation.

Try this prompt in a project where you want to build a small app.

> Use the team to build a local reading tracker. I want to add books, mark them finished and see what I read each month. Ask me about any important choices before you start.

The manager clarifies the brief and writes `requirements.md` before starting implementation. To review the plan first, add “Stop after writing requirements.md and wait for my approval.”

Dev and writer coordinate directly when supported. Otherwise the manager passes along findings, including the final implementation details for the writer to verify. Manager-only delegation is a workflow rule. Hiding workers from the picker doesn't enforce caller permissions.

## Change a role once

Both platforms read the same Markdown files. Edit the appropriate file below, then start a fresh conversation to pick up changes.

| Shared instructions | What to change here |
| --- | --- |
| [Manager](team/manager.md) | Clarifying questions, requirements, delegation and acceptance checks |
| [Dev](team/dev.md) | Implementation, testing and technical handoff |
| [Writer](team/writer.md) | Contents of `doc.md`, including architecture, setup, lessons and portfolio examples |
| [Team rules](AGENTS.md) | Role selection, file ownership and communication |

The files in `.codex/agents/` and `.github/agents/` register the roles and point to their instructions. No generation or synchronization step is needed.

## Switch tools or reuse the team

Finish or pause the current manager and workers before switching. The tools share files but have separate chat histories. Give the next manager any decisions that haven't been written down. For example, ask “Read requirements.md, doc.md if present, and the current changes. Summarize what still needs verification before continuing.”

To reuse the team, copy `AGENTS.md`, `team/`, `.codex/agents/` and `.github/agents/` to the same paths at the destination root. Merge any existing instructions and check for conflicting agent names. Start a fresh session with subagents enabled.
