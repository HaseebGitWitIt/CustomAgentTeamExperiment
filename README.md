# One team for multiple repositories

Run Codex or Copilot from this **control repository**. Give the manager a Jira key. The story proposes a repository by name. Dev implements and tests the story in the selected checkout, writer documents it, and dev opens a feature PR to `main`. Once dev verifies the PR, the manager moves the story to **In Review** and shares the link in Jira and chat.

## Configure the control repository

Install Python 3.9+, Git 2.31+ and GitHub CLI (`gh`). From this directory, have dev run `python3 tools/feature.py init`. Fill in the private, ignored `.env` locally. If upgrading, replace `GITHUB_REPOSITORY` with `WORKSPACE_ROOT`, the absolute path to your checkouts' parent folder. Keep tokens out of chat and version control.

```dotenv
WORKSPACE_ROOT=/Users/alex/code/CustomAgentTeamExperimentImplementations
JIRA_BASE_URL=https://example.atlassian.net
JIRA_EMAIL=automation@example.com
JIRA_API_TOKEN=replace_with_jira_api_token
GH_TOKEN=replace_with_github_pat
```

- **Jira Cloud** — Create an [API token without scopes](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/) for a dedicated account with access to the relevant stories and comments. Grant Browse Projects, Transition Issues and Add Comments. The workflow needs one direct transition to **In Review** without extra required fields.
- **GitHub** — Give a fine-grained token **Contents** and **Pull requests** read and write access to the intended repositories. [Creating a personal repository](https://docs.github.com/en/rest/repos/repos#create-a-repository-for-the-authenticated-user) also requires **Administration** write access and a token that covers the new repository. Existing selections may exclude future repositories. Choose the narrowest access suitable for your workflow. No tool changes token permissions. Protect `main` and `master` on GitHub. Local hooks are bypassable and the shared shell cannot enforce role isolation.

Create the empty parent directory if needed. New configurations default to the control folder's name followed by `Implementations` beside it. For this layout run `mkdir -p ../CustomAgentTeamExperimentImplementations`. Do not create a project subdirectory in advance.

## Run a story

Include a standalone line in the Jira description, for example `Repository: weather-app`. Use a bare repository name in a normal paragraph. Then ask the manager:

> Implement APP-123.

The manager reads the validated field from `jira_get_issue`. Dev inspects the matching GitHub repository and local checkout. A unique registered name retains its owner, alias and relative path. For an unregistered name dev proposes the authenticated personal account, the name as alias and a folder with that name. The sample `example/web-app` entry requires approval to replace its owner and preserves the `web` alias and `web-app` folder. To use another owner, configure an explicit trusted mapping in `repositories.json` first.

Review the proposed owner/name, alias, visibility, path, action and registration before approving any new mapping. An existing clean clone on `main` is reused. Missing clones are fetched from the verified GitHub repository. Only an explicitly approved new target may be created privately with an initial `main`. A 404 may indicate restricted access. Verify access before approving creation. Existing visibility stays unchanged. Dev verifies the origin and installs the shared hooks before registering the prepared target. If setup fails, inspect any created remote or local folder before retrying. Never overwrite an existing folder. See [workflow details](doc.md).

## Client setup

Start in the control repository with MCP and subagents enabled. Use `codex` or `copilot --disable-builtin-mcps --agent manager`. In VS Code Copilot select this repository’s manager. When client approval is needed for a missing checkout, authorize only the scoped preparation command. After reviewing the target’s configuration, grant access to the selected checkout only. Example commands for an existing trusted folder follow.

- **Codex CLI** — `codex --add-dir ../CustomAgentTeamExperimentImplementations/weather-app`
- **Copilot CLI** — `copilot --disable-builtin-mcps --agent manager --add-dir=../CustomAgentTeamExperimentImplementations/weather-app`
- **VS Code Copilot** — Use **File → Add Folder to Workspace** for that checkout.

Confirm the manager sees `jira_get_issue`, `jira_get_comments`, `jira_list_attachments`, `jira_download_attachment` and `jira_mark_in_review`. See [Jira usage](doc.md) for reading feedback, download limits and local cleanup. The team keeps its tools and secrets here and writes the story's `requirements.md` and `doc.md` in the application.

Shared hooks use the control repository’s location and affect everyone using the checkout. Resolve hook conflicts before retrying. Use branches like `feature/create_homepage` and one-line commit descriptions up to 72 characters. Feature PRs require human review and merge.

Run the offline suite with `python3 -B -m unittest discover -s tests -v`.
