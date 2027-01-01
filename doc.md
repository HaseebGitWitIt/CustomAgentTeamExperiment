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
5. The team commits the application changes locally on a feature branch. For authorized Jira delivery, dev publishes that commit and verifies the PR against `main`. The manager moves Jira to **In Review** and comments with the link. A human reviews and merges.

### Implement Jira feedback on an open PR

“Summarize the latest feedback on APP-123” authorizes a read. “Implement the latest Jira feedback on APP-123 and update its existing PR” authorizes the team to change the application, commit the fixes and push to the same PR.

1. The manager reads the issue and comments, checks edits and timestamps and matches the registered repository to the earlier review handoff. Dev verifies that the PR is open and ready for review, then checks its number, URL, repository, `main` base, feature branch and head commit. A clean checkout can contain local commits ahead of the PR. The manager reviews those changes before including them.
2. The manager turns the feedback into observable checks in the application's `requirements.md`. For example, if a reviewer asks for real weather without a Google key, dev starts the server with the key cleared and checks a city outside the sample set. Tests should exercise the provider request, returned forecast, attribution and failure handling. The writer compares the setup instructions with actual behavior. If only documentation changed, the team needs evidence that the existing code already passes the checks. Record any unavailable live checks separately.
3. After local verification and commit, dev rechecks the original PR and its recorded head, pushes the reviewed commit by fast-forward and verifies that the same open PR now points to that commit. The manager reports the PR link, commit and test results and reuses the Jira review handoff.

Dev runs these commands from the control root at the inspection and publication steps respectively. Use the verified checkout and PR URL from the handoff. Substitute the assigned alias, branch and key. The PR title or body must include the key as a standalone identifier.

```sh
python3 -B tools/feature.py inspect-review weather-app feature/create_homepage APP-123 \
  --checkout "$checkout" --pr "$url"
```

Save the result's `base` as `original_head`. This is the PR's original head commit, distinct from its target branch `main`. Review the local `head` and any `ahead` commits. After final review, use the full approved commit ID as `reviewed_head`.

```sh
python3 -B tools/feature.py update weather-app feature/create_homepage APP-123 \
  --checkout "$checkout" --pr "$url" --base "$original_head" --head "$reviewed_head"
```

If the PR closed, its branch changed or a colleague pushed another commit, stop and inspect the latest state. Keep local work and review any differences before resuming. If a push succeeded but verification failed, check the same PR's head first. Retry `update` with the original arguments. When the PR already points to the approved commit, the command returns its URL without another push. If only the Jira handoff failed, retry that step alone.

[tests/test_review.py](tests/test_review.py) exercises inspection, update and retry using simulated service calls. The offline suite checks how the workflow handles a changed PR head. A live update also depends on the account's access and branch settings.

### Automatic local commits

Codex and Copilot follow the same [team instructions](AGENTS.md). **Only dev's assigned application implementation gets an automatic local commit.** You control staging and commits in this agent repository. For example, if dev registers a weather app and implements city search, dev commits the search feature in the weather app and leaves the change to `repositories.json` unstaged here. Read-only work, standalone planning or documentation, and tasks with no changes produce no automatic commit. You can also ask dev to leave application edits uncommitted.

Before editing, dev records the branch, starting commit, staged files and other local changes. Shared hooks require a feature branch such as `feature/create_homepage`. Once checks pass, the writer verifies the documentation and usage figures. The manager reviews the application's final diff and sends dev the exact implementation and test paths along with any related changes to `requirements.md`, `doc.md` and `usage.csv`. Dev reviews the staged diff, commits with hooks enabled and verifies the new HEAD, changed paths and remaining work. This keeps unrelated edits out of the commit.

To check a handoff, run these read-only commands in the application checkout.

```sh
git show --oneline --name-status HEAD
git status --short --branch
```

Match the ID and file list to the handoff. A clean checkout shows only the branch line in the second command. Any pre-existing edits should still be present. If a hook fails or ownership is unclear, the team reports the affected files. On retry, dev checks the recorded commit first and resumes the unfinished step. Pushing and opening a PR require separate authorization, which Jira delivery by key includes.

### Recovery and verification

If the plan changes after inspection, have dev inspect again and review the new proposal. A failed setup may leave a private repository or local directory. Check what exists before retrying. A GitHub 404 can also mean the token lacks access. Verify the account and access before approving creation for a project you expected to exist. Preserve local work and resolve duplicate mappings, origin mismatches or hook conflicts first.

Run the offline tests in the quick start above to exercise story parsing and repository selection. In [tests/test_provision.py](tests/test_provision.py), `test_stale_approval` demonstrates how approval can go stale between lookup and creation. Binding approval to the inspected plan lets the team detect changed mappings before acting. The same approach applies to provisioning other resources from issue trackers.

## Task and token usage

Open [usage.csv](usage.csv) in a spreadsheet. Filter by `task` (for example, `usage-csv`) and sum `total_tokens` across roles to see how many tokens the team used for that task. Each repository keeps its own file.


- `repository_share_pct` divides a row's total by all measured tokens for that repository. Adding a task can change earlier shares. Rounded values may sum to slightly above or below 100%.
- `cache_hit_pct` divides cached input by input for that row. For a task-wide rate, divide the sum of cached input by the sum of input. Both percentage columns use a 0–100 scale. A missing or zero denominator gives `unavailable`.
- Cached input is part of input, and reasoning output is part of output. Use the provider's total directly. Repeated context counts toward token volume. Pricing varies by model and cache use.
- The `model` column lists the models observed when token counts increased. If a role switched models, the row gives their combined usage. Count that row once. Missing metrics appear as `unavailable`.

### Reproduce a measurement

From the control root, run the following in the relevant Codex thread with the task's actual UTC start and review cutoff. The example timestamps illustrate a single interval.

```sh
python3 -B tools/usage.py --start 2026-12-28T21:30:21Z --end 2026-12-28T21:32:45Z
```

[tools/usage.py](tools/usage.py) reads the current worker's local Codex thread using `CODEX_THREAD_ID`. It subtracts the last cumulative counters before the start from the final counters in the interval. For a fresh session, the first observation can establish a zero baseline when the first total matches the first request. Both boundaries are inclusive. Omit `--end` to capture the latest observation. Save the JSON result with its `through` cutoff for the manager. Later review and publication fall outside that snapshot.

### Start and verify a task report

The manager's first authorized write initializes the assigned repository's root `usage.csv` for the participating roles. This includes documentation, fixes and Jira follow-ups. Reuse the same task key and description for retries. Give a distinct follow-up its own key. Skip recording for read-only work or when the user opts out.

This control checkout ignores [usage.csv](usage.csv) in [.gitignore](.gitignore), so the report lives locally. For Jira delivery, wait for checkout and branch preparation. Use the verified application's absolute path to `usage.csv` and include it in the reviewed files.

Try this offline example with Python 3.9+ from the control root. It simulates a measured dev handoff and two missing counters in a temporary folder.

```sh
report_dir=$(mktemp -d)
report() {
  python3 -B tools/usage.py --csv "$report_dir/usage.csv" --repository example \
    --task demo --description 'Review feedback' "$@"
}
report --init
report --role dev \
  --snapshot '{"from":"2026-12-29T18:03:32Z","through":"2026-12-29T18:04:00Z","input_tokens":100,"cached_input_tokens":40,"output_tokens":20,"total_tokens":120}'
report --role manager --snapshot '{}'
report --role writer --snapshot '{}'
report --check
cat "$report_dir/usage.csv"
```

Expect three rows and **partial coverage**. Dev contributes all 120 measured tokens with 40% cached input. Manager and writer have unavailable totals. If every role lacks counters, the total reads `unavailable`. Repeat `report --init` and `report --check` in the same shell to verify the measurements survive a retry. [tests/test_usage.py](tests/test_usage.py) covers repeat submissions.

Each worker sends the manager a snapshot with the role, source, model, UTC interval and available counters. Dev writes the handoffs sequentially. Writer verifies the report against the handoffs. If delegation is unavailable and the manager works alone, the manager records and verifies the task using `--role manager` for both `--init` and `--check`. For a smaller team, repeat `--role` for each participant.

For Codex, replace `--snapshot` with `--start` and optionally `--end` to measure the current thread.

For Copilot CLI, start the task with the final-report option:

```sh
copilot --usage-output-file /private/local/path/copilot-usage.json
```

Choose a private path and delete the report after the role snapshot is recorded. The importer rejects symlinks and reports larger than 5 MiB. It reads only this local JSON file; keep raw logs, prompts and session identifiers out of this document and `usage.csv`. Offline tests cover both the symlink guard and 5 MiB size limit in [tests/test_usage.py](tests/test_usage.py).

Import the verified final report from the repository root:

```sh
python3 -B tools/usage.py \
  --copilot-usage-file /private/local/path/copilot-usage.json \
  --copilot-agent main \
  --csv usage.csv --task copilot-usage-fix \
  --description "Fix Copilot usage capture in task reports" \
  --role writer
```

Repeat the import once for each participating role, changing `--role` and `--copilot-agent` to the exact role and matching key in `agentMetrics`. The importer automatically records a source such as `Copilot CLI agent=main`. It validates top-level `modelMetrics` against all `agentMetrics` partitions, then imports only the requested agent slice so main and subagent usage are not added twice across role rows.

Assign slices only once:

- If the manager is responsible for work in the shared Copilot session, import `--role manager --copilot-agent main`.
- If dev or writer usage is present as a distinct named subagent in that report, import that exact key, such as `--role dev --copilot-agent worker`, and assign it to no other role.
- For a separate worker session, use `--role dev --copilot-agent main` or `--role writer --copilot-agent main` as appropriate. Do not reuse the same slice for another role.
- If the report has no distinct slice attributable to a role, record that role as unavailable rather than assigning `main`, another subagent or an estimated share.

The importer maps `usage.inputTokens`, `usage.cacheReadTokens`, `usage.outputTokens` and `usage.reasoningTokens` to `input_tokens`, `cached_input_tokens`, `output_tokens` and `reasoning_output_tokens`; `total_tokens` is input plus output. Cache and reasoning are subsets and are not added a second time. AI credits and premium requests are ignored.

The importer reads `sessionStartTime` into `from` and leaves `through` as `unavailable`; the report has no session end timestamp. `totalApiDurationMs` is API duration, not wall-clock elapsed time, and is not used as a cutoff. Negative or Boolean counters, incomplete required counters, model/agent mismatches, invalid session token details and duplicate JSON fields fail explicitly. `cacheReadTokens` and `reasoningTokens` are optional: missing reasoning remains `unavailable`, while a valid `tokenDetails.cache_read.tokenCount` can supply cache reads when model metrics omit that field. A missing `sessionStartTime` is recorded as `unavailable`. Retry imports replace only the matching task/role row and preserve other task history.

Only include distinct, attributable intervals. When a thread covers multiple projects, separate the work by time or mark shared work as unallocated. If counters reset or a baseline is missing, use `--snapshot '{}'` to record the role with unavailable counts. The tool excludes missing totals from the denominator.

Before handoff, commit or publication, run `--check` for the exact task and expected roles. A missing file, missing role or pending snapshot fails the check. Restore missing rows with `--init`, collect outstanding handoffs and rerun the check. Report the CSV path, task key, measured total and any unavailable roles.

## Architecture and code flow

### Where the team works

Start with the [team rules](AGENTS.md). The [manager](team/manager.md) coordinates the work, [dev](team/dev.md) prepares the checkout and implements the story, and the [writer](team/writer.md) traces the finished code to keep these diagrams current. The application checkout holds the story files. The tools run from the control repository.

```mermaid
flowchart TD
    subgraph Control["Control repository"]
        Manager["Manager"] -->|Reads and updates stories| JiraTool["tools/jira_mcp.py"]
        Manager -->|Assigns implementation| Dev["Dev"]
        Manager -->|Assigns documentation| Writer["Writer"]
        Dev -->|Selects checkout| Provision["tools/provision.py"]
        Provision -->|Reads and registers mappings| Registry["repositories.json"]
        Dev -->|Manages branches and PRs| Feature["tools/feature.py"]
    end
    JiraTool --> Jira["Jira Cloud"]
    Feature --> GitHub["GitHub"]
    subgraph App["Selected application checkout"]
        Brief["requirements.md"]
        Code["Source and tests"]
        Docs["doc.md"]
    end
    Manager -->|Writes| Brief
    Dev -->|Implements and tests| Code
    Writer -->|Documents| Docs
    Writer -.->|Checks against| Code
```

### Follow APP-123 from Jira to review

For a new story with `Repository: weather-app`, start at `jira_get_issue` in [tools/jira_mcp.py](tools/jira_mcp.py). Follow `weather-app` into [tools/provision.py](tools/provision.py), then use the selected checkout to trace the branch and PR in [tools/feature.py](tools/feature.py). The verified PR URL returns to `jira_mark_in_review` in the Jira tool.

```mermaid
flowchart TD
    Issue["Manager · jira_mcp.py · issue()"] -->|deliveryRepository| Inspect["Dev · provision.py · inspect_target()"]
    Inspect --> Approval{"Does the plan require approval?"}
    Approval -->|Yes| Consent{"Did the user approve this exact plan?"}
    Consent -->|No| Pause["Pause before preparing the checkout"]
    Consent -->|Yes| Prepare["provision.py · prepare()"]
    Approval -->|No| Prepare
    Prepare -->|Plan changed| Inspect
    Prepare -->|Verified checkout| Branch["feature.py · start()"]
    Branch --> Work["Team writes the brief, implements, tests and verifies docs"]
    Work -->|Checks pass and manager reviews the diff| Commit["Dev commits the reviewed application files"]
    Commit --> Publish["feature.py · publish()"]
    Publish -->|PR head matches the commit| Review["Manager · jira_mcp.py · mark_in_review()"]
    Publish -->|Verification fails| Halt["Inspect the PR before retrying publication"]
    Review --> Done["Jira shows In Review with the PR link"]
```

To see why `prepare()` inspects the target again, follow [test_stale_approval](tests/test_provision.py). The test changes the repository state between inspection and preparation, then checks that dev stops before running Git. Run it offline from the control root.

```sh
python3 -B -m unittest discover -s tests -p test_provision.py -k test_stale_approval -v
```
