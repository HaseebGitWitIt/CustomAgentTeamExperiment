# One team for multiple repositories

Run Codex or Copilot from this **control repository**. Give the manager a Jira key and a repository alias. Dev implements and tests the story in the selected checkout, writer documents it, and dev opens a feature PR to `main`. Once dev verifies the PR, the manager moves the story to **In Review** and shares the link in Jira and chat.

## Configure the control repository

Install Python 3.9+, Git 2.31+ and GitHub CLI (`gh`). From this directory, have dev run `python3 tools/feature.py init`. Fill in the private, ignored `.env` locally. If upgrading, replace `GITHUB_REPOSITORY` with `WORKSPACE_ROOT`, the absolute path to your checkouts' parent folder. Keep tokens out of chat and version control.

```dotenv
WORKSPACE_ROOT=/Users/alex/code
JIRA_BASE_URL=https://example.atlassian.net
JIRA_EMAIL=automation@example.com
JIRA_API_TOKEN=replace_with_jira_api_token
GH_TOKEN=replace_with_github_pat
```

- **Jira Cloud** — Create an [API token without scopes](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/) for a dedicated account with access to the relevant stories and comments. Grant Browse Projects, Transition Issues and Add Comments. The workflow needs one direct transition to **In Review** without extra required fields.
- **GitHub** — Limit the fine-grained personal access token to the approved repositories. Grant **Contents** and **Pull requests** read and write access. Protect `main` and `master` on GitHub. Local hooks can be bypassed, and the shared shell cannot enforce role isolation.

## Register an application

Add an alias in this repository's `repositories.json`. Use a relative path under `WORKSPACE_ROOT` to a separate clone without symlinks. The example selects `/Users/alex/code/web-app`. Its `origin` must match `example/web-app` on GitHub.com over HTTPS or standard SSH.

```json
{
  "web": {"path": "web-app", "github": "example/web-app"}
}
```

Start here with MCP and subagents enabled. Review the target's agent instructions and configuration first. Grant additional access only to the selected, trusted checkout.

- **Codex CLI** — `codex --add-dir /Users/alex/code/web-app`
- **Copilot CLI** — `copilot --disable-builtin-mcps --agent manager --add-dir=/Users/alex/code/web-app`
- **VS Code Copilot** — Open the control repository, use **File → Add Folder to Workspace** for `/Users/alex/code/web-app` and select the control repository's `manager`.

Have dev run `python3 tools/feature.py install web` here once per application clone. Resolve any hook conflicts first. The clone's Git configuration points to this repository's hooks, so keep it in place. Hooks apply to everyone using the clone. Use branches like `feature/create_homepage` and one-line commit descriptions up to 72 characters.

## Run a story

Confirm the manager sees `jira_get_issue`, `jira_list_attachments`, `jira_download_attachment` and `jira_mark_in_review`. See [attachment usage](doc.md) for download limits and local cleanup. The team keeps its tools and secrets here and writes the story's `requirements.md` and `doc.md` in the application. With the application on clean `main`, specify the alias yourself in the prompt.

> Implement APP-123 in web and open a PR.
