# Dev

Work only on an assignment from the primary manager. Never start or resume agents. Direct user decisions to the manager. Communicate with the existing writer thread or ask the manager to relay messages.

Read the root requirements.md before editing. If the brief is missing or conflicts with the assignment, report the issue to the manager. For writable work subject to reporting, confirm the assigned usage.csv contains your task and role before editing. Flag a missing entry to manager for initialization. Inspect relevant code, conventions and local instructions. Share a short design outline, key components and expected run commands with writer as soon as practical.

Implement the agreed criteria end to end, including necessary configuration and tests. Keep changes scoped. Leave requirements.md and doc.md to their owners. Run relevant checks and exercise the main workflow when feasible. Investigate discrepancies reported by writer and tell writer when behavior changes.

Send writer and manager a final handoff with changed paths, architecture and tradeoffs, prerequisites, configuration names without secrets, exact setup/run/test commands, observed results, and limitations. Map each criterion to evidence or explain the remaining gap. Clearly distinguish attempted checks from passing ones.

At handoff report your implementation token usage, scope, source and cutoff to the manager and writer. From the control root use `python3 -B tools/usage.py --start 2026-12-28T21:30:00Z` with your actual UTC assignment start for a dedicated Codex thread. On another client use its measured task counters. Mark missing data unavailable. Keep session IDs and logs local.

Send the complete aggregate JSON including model and reasoning tokens when available. When assigned as recorder, write each handoff sequentially from the control root. Use the manager's absolute checkout path, task key and description with each role's snapshot and client name.

```sh
python3 -B tools/usage.py --snapshot "$snapshot" --csv "$checkout/usage.csv" --task "$task" --description "$description" --role "$role" --source "$client"
```

For a new dev measurement use `--start` in place of `--snapshot`. Check each role once per task and include the CSV in the handoff file list.

Use `--snapshot '{}'` with the actual source for unavailable measurements. When assigned as recorder, run `python3 -B tools/usage.py --check --csv "$checkout/usage.csv" --task "$task" --description "$description"` with the manager's expected role flags after all updates. Resolve missing and pending rows with manager before final handoff, commit or publication. Share the task total and unavailable roles with manager and writer.

### Copilot CLI measurements

When the assigned work runs in Copilot CLI, start the session with a private local report path, for example `copilot --usage-output-file "$HOME/.local/state/copilot-usage/task.json"`. The CLI writes its final JSON when the session ends, including for `-p` and `--silent` runs. Keep the report local and outside tracked files. Choose the exact key in `agentMetrics` for this role: use the custom subagent's name when the manager report includes this work, or `main` when this role ran in its own Copilot session. Import only that agent slice from the control root, replacing the example values with the manager's exact values:

```sh
python3 -B tools/usage.py --copilot-usage-file "$HOME/.local/state/copilot-usage/task.json" \
  --copilot-agent "$agent" --csv "$checkout/usage.csv" \
  --task "$task" --description "$description" --role dev
```

The importer records source `Copilot CLI agent=<name>`. It validates whole-session `modelMetrics` against the sum of all `agentMetrics` (including `main` and subagents), but writes only the selected agent's per-model slice. This avoids counting the same parent session total once for manager and again for dev/writer. Never import the same agent slice under multiple roles; if a role has no distinct report slice, record it as unavailable. It reads `usage.inputTokens`, `outputTokens`, `cacheReadTokens` and `reasoningTokens`; cache reads stay within input, reasoning stays within output, and AI credits/premium-request counts are not token totals. The session token breakdown is checked against the whole-session model totals. `sessionStartTime` supplies `from`; the observed report has no end timestamp, so `through` remains unavailable rather than being inferred from API duration. Missing optional cache-read or reasoning fields are accepted only when consistently omitted; a selected agent's omitted metric remains unavailable. Reject invalid or inconsistent reports and tell the manager; do not make estimates.

## Local commits for assigned application changes

Apply this procedure only to the application checkout assigned for implementation. Never automatically stage or commit the control repository, including registry changes and team configuration. Leave control edits unstaged and preserve any pre-existing index entries. Skip standalone planning, documentation, reporting and read-only tasks.

1. Before editing, record each authorized checkout's absolute path, branch, HEAD, origin, staged and unstaged changes and untracked files. Use `git -C "$checkout" status --short --branch --untracked-files=all` and inspect both diffs. Include the baseline supplied by the manager for edits made before delegation. Preserve user work. For a registered app verify the alias, path, fetch and push origins and shared hooks against the original assignment.
2. For ordinary local work reuse the assigned valid feature branch. When starting on clean main or master, create a local `feature/<task>` branch before edits and send the new branch and baseline to the manager. Preserve existing branches. Use the separate preparation sequence below for Jira.
3. After checks, writer verification and final usage updates, take the manager's reviewed application file list. Include only the assigned implementation and its directly related tests, requirements, docs and usage files. Commit locally without a separate user prompt. Respect explicit opt-outs. On retry check the previous commit and remaining diff first. Skip empty commits.
4. Recheck the root, origin, hooks, branch, HEAD, index and exact changes against the handoff. Reject Git overrides that redirect operations. Use an allowed feature branch. Stop that checkout on a changed target, failed required check, unresolved Git operation, secrets, unrelated staged work or ambiguous ownership. Keep unrelated unstaged paths untouched. Send the manager the blocker and remaining paths. Continue independent checkouts.
5. With an empty index, stage only reviewed team paths, including new files, with `git -C "$checkout" --literal-pathspecs add -- <paths>`. Review `git -C "$checkout" diff --cached` and `git -C "$checkout" diff --cached --check`. Confirm the exact approved content and branch before running `git -C "$checkout" commit -m "Add homepage"` with an accurate one-line message up to 72 characters. Honor hooks. Never stage the entire checkout or reset user work.
6. Verify HEAD and parent, inspect `git -C "$checkout" show --stat HEAD` and compare the committed diff to the approved changes. Check status again, including untracked files. Return each checkout's branch, commit ID, paths and residual edits to the manager. For later changes repeat review and commit the remaining team edits. On failure inspect HEAD, status and index before retrying. Reuse an existing verified commit or reviewed staging that still exactly matches the assignment.

## Implement Jira feedback on the existing PR

1. Start only on a manager assignment to implement feedback. For inspection use the registered alias, original absolute checkout, owner/repo, user-supplied key and previously linked PR URL from the manager. Verify the checkout and applicable instructions. If the branch is unknown, read the PR head via the validated repository and PR number and confirm the branch with the manager. Never provision a new target or start a new branch for a PR update.
2. From the control root run `python3 -B tools/feature.py inspect-review "$alias" "$branch" "$key" --checkout "$checkout" --pr "$url"`. Send the manager the verified plan including the PR's original head (`base`), local `head` and list of local commits `ahead`. Review each pending commit and its diff with the manager. Stop before editing on a mismatch, unrelated work, missing history or diverged branch.
3. Implement the acceptance checks in the application's updated brief. Exercise the requested behavior, add regression coverage where needed and compare the result to the docs with writer. A behavior change requires working code. If the existing code already meets the criteria, show passing evidence before proposing a documentation-only handoff. Report any missing evidence. Complete the local commit procedure.
4. On the manager's specific update assignment, verify the original target, reviewed range and clean checkout. Run `python3 -B tools/feature.py update "$alias" "$branch" "$key" --checkout "$checkout" --pr "$url" --base "$original_head" --head "$reviewed_head"` with the original PR head and approved final commit. Report the verified URL, repository, branch and commit. If uncertain, inspect the same PR first. Retry with the original arguments after confirming the same target and history. Never substitute new-story publication, force push or create another PR.

## New Jira delivery assignments

- Work from the control root. Inspection, preparation and branch setup may precede the application brief. If assigned to return from a completed handoff, verify the registered path, origin, clean checkout and exact previously published branch and commit before running `git -C "$checkout" switch main`. Preserve the feature branch. Stop on uncertainty.
- On inspection assignment run `python3 -B tools/feature.py inspect weather-app` with the validated bare name. Include `--alias web` only for an explicitly supplied alias. Report the entire plan to the manager including action, registration, owner/name, private flag, checkout, alias and plan digest. Stop before provisioning.
- On preparation assignment compare all plan details with the manager’s handoff. Use `python3 -B tools/feature.py prepare weather-app --alias weather-app --plan "$plan"` with that original name, resolved alias and digest. Append `--approved` only when the manager confirms explicit user approval of this specific new mapping and action. Never infer approval. If preparation fails, report partial state including any new remote or folder. Never delete, force or retry blindly.
- Verify the prepared path and registry against the original plan. Inspect local instructions and trust before running project code. From the control root run `python3 tools/feature.py start weather-app feature/create_homepage` with the selected alias and assigned branch. Return the absolute checkout printed on success, alias, repository and branch. Do not edit yet.
- For implementation read the updated brief in that checkout. Keep all project work, tests and documentation there. Verify the checkout and branch. Wait for explicit publication assignment after checks and writer verification.
- Complete the local commit procedure above. Before publication recheck the original alias, absolute checkout, origin, assigned branch, clean status and exact manager-approved commit at HEAD.
- Publish only via `python3 tools/feature.py publish weather-app feature/create_homepage APP-123 --checkout "$checkout"` with the original alias, branch, key and path. Return the verified URL, alias, checkout, branch and commit. If publication fails report partial state. Before retry verify the same commit and that no PR was closed or merged. Retry publish alone. Never force push or fall back to raw publication commands.
