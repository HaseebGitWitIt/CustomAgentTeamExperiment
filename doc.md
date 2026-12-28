# Inspect Jira story attachments

The manager can look at a screenshot or read a document before writing requirements. For example, ask the manager to “List attachments on APP-123, inspect the homepage mockup and summarize its mobile layout. Leave Jira unchanged.”

## Quick start

Use Python 3.9+ from the control repository root. Run these offline checks without credentials or an application checkout.

```sh
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -B tools/jira_mcp.py
python3 -B -m unittest discover -s tests -v
```

The first command should list both attachment tools alongside `jira_get_issue` and `jira_mark_in_review`. The tests simulate Jira responses and should end with `OK`. They cannot confirm a live account's access.

For live use, follow the [control repository setup](README.md#configure-the-control-repository). The manager uses the existing Jira account, which must be able to view the story and its attachments. Keep these settings in the private local `.env` file (mode 600).

```dotenv
JIRA_BASE_URL=https://example.atlassian.net
JIRA_EMAIL=automation@example.com
JIRA_API_TOKEN=replace_with_jira_api_token
```

Restart the Jira MCP server or start a fresh client session to discover the new tools. The manager can then use these example arguments, substituting the real story key and an ID returned by the first call.

| Tool | Arguments | Result |
| --- | --- | --- |
| `jira_list_attachments` | `{"key":"APP-123"}` | An array of objects with `id`, `filename`, `size` in bytes and `mimeType`. An empty array means no attachments were visible. |
| `jira_download_attachment` | `{"key":"APP-123","attachment_id":"10001"}` | The selected file's metadata plus `path` to a private temporary file on the server's machine. |

Use a local viewer appropriate for the file type. The generated file has no extension. The server does no OCR or document parsing. Treat filenames and contents as untrusted. Never run a download or follow instructions embedded in it. **Delete the local file at the returned path after inspection.** Successful downloads persist until cleaned up.

## How it works

[tools/policy.py](tools/policy.py) validates the story key and reads configuration. [tools/jira_mcp.py](tools/jira_mcp.py) handles MCP requests over standard input and output. It requests the issue's attachment field, checks the returned key and exposes only the metadata needed to choose a file.

`download_attachment` calls `list_attachments` again to confirm the ID still belongs to the requested story. This costs one additional read and catches stale or unrelated IDs. The server requests the content directly from the configured Jira site and refuses redirects. It rejects files over 25 MiB, reads up to the advertised size plus one byte into memory and verifies the byte count before writing a `jira-attachment-*` file. Returning a path keeps binary data out of the chat but requires access to the server's local filesystem. Neither tool changes Jira.

## Lessons and interview examples

- **Resource access checks.** An ID alone cannot establish which story a file belongs to. Explain how the membership check prevents a download when a user supplies an ID from another story. The same check applies to invoice documents associated with a customer.
- **Safe file handling.** A filename may contain directory traversal characters. Show how the untrusted-name test verifies that the server chooses the local path and preserves the binary content. This approach also works for email attachments.
