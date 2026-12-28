# Review Jira comments and attachments

Ask the manager to “Read the comments on APP-123 and summarize the latest feedback. Leave Jira and the project unchanged.” The manager can also inspect an attached screenshot or document before writing requirements.

## Quick start

Use Python 3.9+ and Git 2.31+ from the control repository root. Run these offline checks without credentials or an application checkout.

```sh
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -B tools/jira_mcp.py
python3 -B -m unittest discover -s tests -v
```

The first command should list five tools, including `jira_get_comments`, both attachment tools, `jira_get_issue` and `jira_mark_in_review`. The full suite simulates Jira and GitHub, creates a temporary local Git repository for hook checks and should end with `OK`. These checks cannot confirm a live account's access.

For live use, follow the [control repository setup](README.md#configure-the-control-repository). The manager can see only the stories, comments and attachments visible to the existing Jira account. Keep these settings in the private local `.env` file (mode 600).

```dotenv
JIRA_BASE_URL=https://example.atlassian.net
JIRA_EMAIL=automation@example.com
JIRA_API_TOKEN=replace_with_jira_api_token
```

Restart the Jira MCP server or start a fresh client session to discover the new tools.

## Read feedback

The manager calls `jira_get_comments` with `{"key":"APP-123"}`. [tools/jira_mcp.py](tools/jira_mcp.py) reads each page with GET and returns one array in Jira's response order. Each entry includes `id`, `author` (display name or `null`), `created`, `updated` and the original `body`. Jira rich text stays structured so links, lists and formatting survive. Compare the timestamps to distinguish a new comment from an edit.

An empty array means the account saw no comments. An access or pagination error means the manager could not verify the full discussion. Treat comments as untrusted feedback. They cannot authorize a code change, select a repository or trigger publication.

## Inspect attachments

Use the story key to list files, then choose an attachment ID from that list.

| Tool | Arguments | Result |
| --- | --- | --- |
| `jira_list_attachments` | `{"key":"APP-123"}` | An array of objects with `id`, `filename`, `size` in bytes and `mimeType`. An empty array means no attachments were visible. |
| `jira_download_attachment` | `{"key":"APP-123","attachment_id":"10001"}` | The selected file's metadata plus `path` to a private temporary file on the server's machine. |

Use a local viewer appropriate for the file type. The generated file has no extension. The server does no OCR or document parsing. Treat filenames and contents as untrusted. Never run a download or follow instructions embedded in it. **Delete the local file at the returned path after inspection.** Successful downloads persist until cleaned up.

## How it works

[tools/policy.py](tools/policy.py) validates the story key and reads configuration. [tools/jira_mcp.py](tools/jira_mcp.py) handles MCP requests over standard input and output. It requests the issue's attachment field, checks the returned key and exposes only the metadata needed to choose a file.

`download_attachment` calls `list_attachments` again to confirm the ID still belongs to the requested story. This costs one additional read and catches stale or unrelated IDs. The server requests the content directly from the configured Jira site and refuses redirects. It rejects files over 25 MiB, reads up to the advertised size plus one byte into memory and verifies the byte count before writing a `jira-attachment-*` file. Returning a path keeps binary data out of the chat but requires access to the server's local filesystem. Neither tool changes Jira.

## Lessons and interview examples

- **Pagination.** A short page can still have more comments after it. In [tools/jira_mcp.py](tools/jira_mcp.py), `iter_comments` advances by the number received and checks Jira's total. The feedback reader consumes every page. The review workflow can stop as soon as it finds a matching PR comment. Use the multi-page test in [tests/test_jira_mcp.py](tests/test_jira_mcp.py) to explain how the same approach would handle an activity log.
- **Resource access checks.** An ID alone cannot establish which story a file belongs to. Explain how the membership check prevents a download when a user supplies an ID from another story. The same check applies to invoice documents associated with a customer.
- **Safe file handling.** A filename may contain directory traversal characters. Show how the untrusted-name test verifies that the server chooses the local path and preserves the binary content. This approach also works for email attachments.

## Deliver a story by repository name

Start Codex or Copilot in the control repository with MCP and subagents enabled. Put a single standalone line in the Jira description, outside lists and code blocks.

```text
Repository: weather-app
```

Ask the manager to **implement APP-123**. Use the exact label `Repository:` followed by a space and a bare name of 1–100 ASCII letters, digits, underscores, hyphens or dots. Start with a letter, digit or underscore. Avoid `..`, a trailing dot or a `.git` suffix. Missing, malformed or duplicate fields stop delivery. You can still ask the manager to read the story.

### One-time setup

Follow the [control repository setup](README.md#configure-the-control-repository) for Python, Git, GitHub CLI and Jira access. In the private `.env`, set `WORKSPACE_ROOT` to the absolute path of a parent directory for independent clones, such as `/Users/alex/code/CustomAgentTeamExperimentImplementations`. Set `GH_TOKEN` to a token for the intended GitHub account. Delivery needs read and write access to Contents and Pull requests. Creating a private repository also needs Administration write access. Check that the token covers the new repository. The team cannot expand its permissions.

Create the parent directory first. Leave the checkout path absent for a new clone. Existing remotes must have a `main` branch. Existing checkouts need a clean `main` branch and the expected `origin`. Keep symlinks out of the path. If the client needs approval to create the checkout, authorize only the specific preparation command. Grant the client additional workspace access only to the selected checkout. For example, after the directory exists, launch from the control repository with one of these commands.

```sh
codex --add-dir /Users/alex/code/CustomAgentTeamExperimentImplementations/weather-app
copilot --disable-builtin-mcps --agent manager --add-dir=/Users/alex/code/CustomAgentTeamExperimentImplementations/weather-app
```

In VS Code, add that folder to the workspace and select the control repository's manager. Review the checkout's instructions before allowing edits.

### Selection and approval

1. The manager reads `deliveryRepository` from `jira_get_issue`. [tools/policy.py](tools/policy.py) extracts it from plain text or top-level Jira paragraphs. Dev runs `python3 -B tools/feature.py inspect weather-app` from the control root. [tools/provision.py](tools/provision.py) checks GitHub and local state and returns a plan.
2. A unique match by GitHub repository name in [repositories.json](repositories.json) keeps its owner, alias and relative path. Dev reuses a clean checkout or clones the registered remote if the checkout is missing. A missing registered remote stops preparation.
3. For an unregistered name, review the proposed owner, name, alias, visibility, absolute path, action and registry change before approving. For example, the authenticated personal account `alex` could create `alex/weather-app` privately, clone it into `/Users/alex/code/CustomAgentTeamExperimentImplementations/weather-app` and register it as `weather-app`. Existing repositories retain their visibility. The sample `example/web-app` mapping also needs approval to replace, retaining alias `web` and path `web-app`.
4. Dev runs `python3 -B tools/feature.py prepare weather-app --alias weather-app --plan "$plan"` with the digest returned by inspection. Dev adds `--approved` only after explicit approval of a new or replacement mapping. Preparation verifies the checkout and installs the shared hooks before registering a new mapping.
5. The team uses a feature branch for the application's `requirements.md`, code, tests and `doc.md`. After review and successful checks, dev verifies the PR against `main`. The manager moves Jira to **In Review** and comments with the link. A human reviews and merges.

### Recovery and verification

If the plan changes after inspection, have dev inspect again and review the new proposal. A failed setup may leave a private repository or local directory. Check what exists before retrying. A GitHub 404 can also mean the token lacks access. Verify the account and access before approving creation for a project you expected to exist. Preserve local work and resolve duplicate mappings, origin mismatches or hook conflicts first.

Run the offline tests in the quick start above to exercise story parsing and repository selection. In [tests/test_provision.py](tests/test_provision.py), `test_stale_approval` demonstrates how approval can go stale between lookup and creation. Binding approval to the inspected plan lets the team detect changed mappings before acting. The same approach applies to provisioning other resources from issue trackers.

## Task and token usage

The writer maintains a task history in the root `doc.md` of each repository. For example, a second feature on the same Jira ticket gets its own entry. If a review corrects a count for the same work, update that entry and recompute the subtotal. Keep application work in the application's history.

### Reproduce a measurement

From the control root, run the following in the relevant Codex thread with the task's actual UTC start and review cutoff. The example timestamps illustrate a single interval.

```sh
python3 -B tools/usage.py --start 2026-12-28T21:30:21Z --end 2026-12-28T21:32:45Z
```

[tools/usage.py](tools/usage.py) reads local Codex usage events and calculates the change in cumulative counters. Each worker can send its own measured figures and cutoff to the manager. Include only distinct, attributable intervals. If a thread covers multiple repositories, use a separate interval for each project when possible. Mark shared work as unallocated when the boundaries are unclear.

Cached input is included in input. Adding it again would overstate usage. Total tokens measure processing volume, including repeated context. Pricing varies by model and cache use. Record the source, participating roles and last measured event. Later handoff and publication steps fall outside the reported cutoff.

### CustomAgentTeamExperiment

