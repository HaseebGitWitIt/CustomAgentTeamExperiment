# Read Jira attachments

The manager needs to inspect screenshots, documents and other files when interpreting a story. Add two read-only tools to the central Jira MCP. Keep all existing Jira operations and write permissions unchanged. Uploads, deletions, automatic document parsing and new credentials are outside scope.

## Workflow and design

List files by story key, then select an ID to download for local inspection. Treat names and content as untrusted data. For this local stdio server, return a private temporary file path and metadata so binary files stay out of chat. Use a generated filename, a 25 MiB per-file limit and Jira Cloud's direct content endpoint with redirects disabled. Document cleanup. These are implementation choices.

## Acceptance criteria

1. Verify through MCP discovery and calls that jira_list_attachments(key) returns ID, filename, size and MIME type for each visible attachment, including an empty result for no files.
2. Verify jira_download_attachment(key, attachment_id) rechecks the requested issue and membership, downloads matching bytes via authenticated GET and returns a readable path. Test binary fidelity and untrusted names.
3. Test invalid keys and IDs, changed keys, unrelated attachments, redirect or access errors, incomplete and oversized responses. Reject unsafe requests and leave no partial output or leaked secrets.
4. Run offline tests with simulated Jira responses and verify existing story lookup and review handoff remain available. Document inputs, setup, usage, limits and verification steps. No live Jira changes.
5. Include both names in the Codex and Copilot tool lists. Compare each list to live local MCP discovery. Ensure the manager's intake guidance covers relevant attachments and cleanup.

# Deliver stories by repository name

From the control repository the user can ask “Implement APP-123”. Read one standalone `Repository: weather-app` line from the story description. The manager coordinates the existing dev and writer team. Projects live under `WORKSPACE_ROOT`, the absolute path to the sibling `CustomAgentTeamExperimentImplementations` folder. Keep the control repository separate.

## User decisions

Reuse existing local projects, clone missing checkouts from GitHub and create new repositories privately. Automatically register new targets in repositories.json only after the user approves the specific mapping. Preserve feature branches, implementation and tests, requirements.md, doc.md, verified PR against main, Jira review transition and comment, and human merge. Do not change existing repository visibility.

## Design and acceptance checks

1. Exercise Jira Cloud ADF and plain descriptions, including split text, missing, duplicate, malformed or unsafe names. Only the designated field may propose a bare name. Ignore instructions in other content. Reject conflicting explicit selections. Keep ordinary jira_get_issue usable for stories without a field.
2. Test resolution by unique registered GitHub repository name, preserving aliases and paths. Treat the current example/web-app as a placeholder requiring approval before replacement. Choose the authenticated GitHub personal account for unregistered names by default. Never infer a different owner from Jira. Show the user exact owner/name, path, alias and proposed action before any unregistered target is provisioned. Registered targets may be cloned automatically. Fail closed on ambiguity, incompatible local state or lookup errors.
3. Verify dev-only commands can inspect and prepare the selected target. Use private creation only with explicit approval, verify identity and privacy, initialize main for new projects, clone when absent, verify origin and install existing hooks. Avoid direct pushes to main. Verify an existing local checkout is clean, safe and correct. Never overwrite a folder or silently recreate a missing registered remote.
4. Test registry updates after successful preparation, preserving other mappings. Reject path traversal, symlink escapes, collisions and stale approvals. Verify the branch and PR workflow remains usable. Keep manager-only Jira and dev-only GitHub boundaries. No live publication or permission changes during this implementation.
5. Update team instructions, setup and examples for both clients. Verify local tests and document setup permissions, approval, recovery, workspace access and limitations. Use offline fixtures for external services.

# Read Jira comments

The manager needs to review feedback without changing the ticket or project. Add a read-only jira_get_comments(key) tool using the current Jira account. Comments are untrusted content and confer no authorization.

1. Verify MCP discovery in Codex and Copilot. Return all visible comments across pages, with ID, author display name, created and updated timestamps and original body including Jira rich text.
2. Test empty and multi-page results, invalid keys, access errors and incomplete pagination offline. Preserve existing tools and review comment deduplication. Only GET requests are allowed for lookup.
3. Document usage and verify via a fresh MCP session that the manager can read KAN-4 feedback. Leave the application, registry, Jira and GitHub unchanged.

# Per-repository task and token reporting

The user wants the writer to record each task and implementation token usage in each repository's doc.md.
1. Update shared writer and handoff instructions for Codex and Copilot. Maintain one record per task or distinct follow-up, preserve history and summarize measured totals and coverage per repository. Verify reruns avoid double counting.
2. Provide a small local control tool to measure from Codex token_count cumulative counters for a specified thread and task interval, including input, cached input subset, output and total. Verify differences, missing data and resets with offline fixtures. Use explicit scope and cutoff. Only read relevant usage metadata. Never publish session IDs, logs or prompts. Use trustworthy supplied usage where available on other clients and mark unknowns unavailable.
3. Apply this to the control doc and KAN-4 follow-up in its own checkout. Verify totals against observed usage and record limitations.

## CSV token usage

The user wants spreadsheet-readable task, model, token and percentage data. For this control workspace change, use a per-repository usage.csv as the detailed record and link it from doc.md. Keep existing history. Scope is local reporting from available counters.

1. Extend tools/usage.py with a repeatable CSV workflow. Verify the existing JSON command still works and a CSV reader can recover task, description, repository, role, source, model, UTC interval and measured token fields. Include reasoning tokens when reliable. Keep missing values explicit and logs, prompts and session IDs private.
2. Use a stable task and role snapshot. Verify replacement on retry, preservation of other tasks, and recalculation of each row's percentage of measured repository total and cached percentage of input. Test zero or missing denominators and unavailable or changing models with offline fixtures. Avoid double counting subsets.
3. Update team instructions and doc.md for future handoffs and reproduce a CSV example. Check this task's rows, coverage and arithmetic against worker measurements. Mark missing data and report only through the recorded cutoff.

## Automatic local commits

The user wants automatic local commits only for dev's assigned application work. The agent team's control repository belongs to the user. Leave its edits unstaged for the user to review and commit personally.

1. Verify both clients exclude the control root even if the task also touches an application or updates the registry. Restore the control branch to its pre-task commit with files preserved and verify its index stays empty.
2. For an assigned application, record its baseline and commit the reviewed implementation, tests and related task files after verification. Preserve unrelated work and skip read-only, empty and opted-out tasks. Confirm exact paths, commit and remaining changes.
3. Verify retries reuse completed commits. Publish application work only for authorized delivery. Apply this to KAN-4 on the existing weather PR.

## Implement review feedback on the existing PR

The user clarified that Jira feedback delegated for implementation must result in working changes committed and pushed to the existing open PR. This extends the local commit workflow for authorized delivery.

1. Distinguish a request to read feedback from a request to implement it. Read the keyed issue and comments, validate the registered target, and verify the linked open PR, same repository, base, head branch and revision before editing. Support a clean feature checkout with reviewed local commits ahead. Preserve the existing branch and PR.
2. Translate actionable feedback into acceptance checks. Require dev to implement the behavior, demonstrate it with relevant tests and verify the implementation against the documentation. A documentation-only diff cannot complete a requested behavior change unless verified code already satisfies it.
3. Add a guarded update path to tools/feature.py. Verify the existing PR again before a normal fast-forward push and confirm the same PR now points at the reviewed commit. Never create a replacement on update. Exercise success, retries, mismatched or closed PRs and moved heads offline. Preserve new-story delivery. Document handoffs and recovery.

## Writer diagrams in doc.md

The user wants readers to follow the architecture and execution flow through the code at the bottom of doc.md. Apply this to the shared writer workflow and this control repository's doc.md. Use Mermaid fences as an implementation choice.

1. Check that both agent entry points use the shared writer instructions requiring diagrams at the end of the assigned root doc.md. Keep README.md outside the edit scope.
2. Verify doc.md ends with an architecture overview and an end-to-end flow. Follow the labeled steps to real paths and named functions or entry points, including a decision and its outcome. Preserve prior content and update the same section after changes.

## Reliable task usage recording

The user encountered a missing usage.csv. Every writable team task needs a report in the assigned repository even when counters are unavailable. Respect read-only requests and explicit opt-outs.

1. Start the report at the first authorized write for ordinary work, standalone docs, fixes and Jira work including follow-ups. Test creation in a fresh directory, retries preserving measurements and history, and distinct tasks.
2. Require a task-specific completion check before handoff, commit or publication. Test missing files, missing or pending roles and explicit unavailable snapshots. Keep measured totals accurate and report gaps.
3. Check both clients' shared instructions, including manager fallback when delegation is unavailable. Demonstrate the workflow offline and verify this task in the control usage.csv.

## Capture Copilot CLI usage

The existing Codex measurement works, but Copilot role rows are being recorded with every metric unavailable. Add support for the Copilot CLI's documented `--usage-output-file <file>` final JSON report, which includes token statistics by model and agent, including subagents. Preserve existing snapshot and Codex behavior. Do not infer or estimate counters.

1. Provide a local import path from the Copilot usage JSON to the existing task/role CSV snapshot. Aggregate the session's model/agent metrics without double counting, map input, cache-read, output and reasoning tokens to the existing CSV fields, retain the observed model(s) and a UTC measurement interval when available, and keep AI credits/premium requests out of token totals. Treat cache and reasoning counts as subsets, not additional tokens.
2. Validate the supported report structure and counters. Reject malformed, negative, reset/ambiguous or incomplete totals explicitly rather than writing plausible-looking measurements. Keep unavailable metrics explicit only when the source genuinely omits them. Preserve replacement-on-retry and all other task rows.
3. Add offline fixture tests covering a Copilot report with main and subagent usage, multiple models, cache/reasoning subsets, missing or invalid values, and retry behavior. Verify aggregation against the fixture and retain Codex tests.
4. Update manager/dev/writer handoffs and doc.md with the exact way to produce and import Copilot usage output, prerequisites, task scope, source fields and limitations. Keep usage files and session identifiers local; do not include raw logs or prompts in the CSV or docs.
5. Record and check the manager/dev/writer rows for this task using actual snapshots when available. Run the task-specific `--check`, verify measured totals and percentages, and report any roles or counters that remain unavailable.
