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
