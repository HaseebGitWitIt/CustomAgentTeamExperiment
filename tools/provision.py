"""Dev-only inspection, checkout preparation and approved registry updates."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from git_support import check_repo, current, git, hooks
from policy import CONTROL, PLACEHOLDER, checkout_path, registry, repository_name, require, setting


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def github(path, body=None, *, allow_missing=False):
    req = urllib.request.Request("https://api.github.com/" + path,
                                 json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": "Bearer " + setting("GH_TOKEN"),
                                  "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
            result = json.load(response)
            require(isinstance(result, dict), "Expected a GitHub object.")
            return result
    except urllib.error.HTTPError as exc:
        if allow_missing and exc.code == 404 and body is None:
            return None
        raise ValueError(f"GitHub HTTP {exc.code}. Check account, repository and access.") from None
    except (OSError, ValueError):
        raise ValueError("GitHub response unavailable. Inspect state before retry.") from None


def verify_remote(info, repo, *, created=False):
    require(isinstance(info["full_name"], str) and info["full_name"].lower() == repo.lower() and type(info["id"]) is int
            and type(info["private"]) is bool and info["archived"] is False
            and info["disabled"] is False, "Unexpected or unavailable GitHub repository.")
    if created:
        require(info["private"] is True, "Cannot confirm private creation. Inspect GitHub.")


def create_private(repo):
    created = github("user/repos", {"name": repo.split("/")[1], "private": True, "auto_init": True})
    verify_remote(created, repo, created=True)
    path = "repos/" + repo
    branch = created["default_branch"]
    if branch != "main":
        require(isinstance(branch, str) and branch and branch not in (".", ".."),
                "Check the new default branch.")
        github(path + "/branches/" + urllib.parse.quote(branch, safe="") + "/rename",
               {"new_name": "main"})
    info = github(path)
    verify_remote(info, repo, created=True)
    require(info["id"] == created["id"] and info["default_branch"] == "main",
            "Check the new repository and main branch before retry.")


def local_state(checkout, repo, *, install=False, expected_head=None):
    require(checkout.is_dir() and (checkout / ".git").is_dir()
            and not (checkout / ".git").is_symlink(), "Expected a standalone checkout.")
    previous = Path.cwd()
    try:
        os.chdir(checkout)
        check_repo(repo)
        require(current() == "main", "Expected clean main. Review the previous handoff first.")
        require(not git("--no-optional-locks", "status", "--porcelain", "--untracked-files=all"),
                "Expected a clean working tree.")
        head = git("rev-parse", "--verify", "HEAD")
        require(expected_head is None or expected_head == head, "Local branch changed. Inspect again.")
        if install:
            hooks(install=True)
        return head
    finally:
        os.chdir(previous)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def inspect_target(name, alias=None):
    name = repository_name(name)
    data = registry()
    matches = [key for key, item in data.items()
               if item["github"].split("/")[1].lower() == name.lower()]
    require(len(matches) <= 1, "Multiple registered owners or aliases match this repository.")
    selected = matches[0] if matches else name
    require(alias is None or alias == selected, "Explicit alias conflicts with the story.")
    require(matches or selected not in data, "Alias already in use.")
    entry = data.get(selected)
    registered = bool(entry and entry["github"].lower() != PLACEHOLDER)
    relative = entry["path"] if entry else name
    checkout = checkout_path(data, selected, relative)
    require(checkout.parent.is_dir(), "Expected an existing parent directory.")
    if registered:
        repo = entry["github"]
    else:
        user = github("user")
        require(user["type"] == "User" and re.fullmatch(r"[A-Za-z0-9-]+", user["login"]),
                "Expected an authenticated GitHub personal account.")
        repo = user["login"] + "/" + name
        require(repo.lower() != PLACEHOLDER, "Reserved placeholder repository.")
    exists = checkout.exists()
    head = local_state(checkout, repo) if exists else None
    remote = github("repos/" + repo, allow_missing=not registered and not exists)
    if remote is None:
        require(not registered and not exists, "Check repository access before continuing.")
        action = "create-private-and-clone"
    else:
        verify_remote(remote, repo)
        action = "reuse" if exists else "clone"
    plan = {"alias": selected, "github": repo, "checkout": str(checkout), "path": relative,
            "action": action, "registration": "existing" if registered else
            ("replace-placeholder" if entry else "add"), "approval_required": not registered,
            "private": remote["private"] if remote else True,
            "remote_id": remote["id"] if remote else None, "head": head}
    plan["plan"] = digest([data, plan])
    return plan


def register(data, plan):
    updated = dict(data)
    updated[plan["alias"]] = {"path": plan["path"], "github": plan["github"]}
    path = CONTROL / "repositories.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=CONTROL, delete=False) as output:
        temp = Path(output.name)
    try:
        temp.write_text(json.dumps(updated, indent=2) + "\n")
        require(registry() == data, "Registry changed. Inspect again.")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(name, alias, expected, approved):
    plan = inspect_target(name, alias)
    require(expected == plan["plan"], "Target or registry changed. Inspect again.")
    require(approved or not plan["approval_required"], "Obtain approval for this exact plan first.")
    data = registry()
    require(expected == digest([data, {k: v for k, v in plan.items() if k != "plan"}]),
            "Registry changed. Inspect again.")
    repo = plan["github"]
    checkout = Path(plan["checkout"])
    if plan["action"] == "create-private-and-clone":
        create_private(repo)
    require(github("repos/" + repo + "/branches/main")["name"] == "main",
            "Expected a remote main branch.")
    if plan["action"] != "reuse":
        require(checkout_path(data, plan["alias"], plan["path"]) == checkout, "Checkout changed.")
        checkout.mkdir()  # Reserve an absent directory exclusively. Never reuse an empty folder.
        git("clone", "--branch", "main", "--no-recurse-submodules", "--",
            "https://github.com/" + repo + ".git", str(checkout))
    require(checkout_path(data, plan["alias"], plan["path"]) == checkout, "Checkout changed.")
    local_state(checkout, repo, install=True, expected_head=plan["head"])
    require(registry() == data and checkout_path(data, plan["alias"], plan["path"]) == checkout,
            "Mapping changed during preparation. Inspect again.")
    if plan["approval_required"]:
        register(data, plan)
    return checkout
