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
