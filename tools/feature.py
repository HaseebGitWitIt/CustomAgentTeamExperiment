#!/usr/bin/env python3
"""Dev's feature branch workflow and local Git hooks."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from policy import CONTROL, initialize, issue_key, require, review_url, setting, target


HOOKS = ("pre-commit", "commit-msg", "pre-push")


def run(*args, allowed=(0,)):
    env = None
    if args[0] == "gh" or args[:2] in (("git", "fetch"), ("git", "ls-remote"), ("git", "push")):
        env = dict(os.environ, GH_TOKEN=setting("GH_TOKEN"), GH_PROMPT_DISABLED="1",
                   GIT_TERMINAL_PROMPT="0")
        if args[0] == "git":
            # Ignore other credential stores for these calls only.
            env.update(GIT_CONFIG_COUNT="4", GIT_CONFIG_KEY_0="credential.helper",
                       GIT_CONFIG_VALUE_0="", GIT_CONFIG_KEY_1="credential.https://github.com.helper",
                       GIT_CONFIG_VALUE_1="!gh auth git-credential",
                       GIT_CONFIG_KEY_2="url.https://github.com/.insteadOf",
                       GIT_CONFIG_VALUE_2="git@github.com:",
                       GIT_CONFIG_KEY_3="url.https://github.com/.insteadOf",
                       GIT_CONFIG_VALUE_3="ssh://git@github.com/")
    p = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    require(p.returncode in allowed, f"{args[0]} {args[1]} failed (exit {p.returncode}).")
    return p.stdout.strip()


def git(*args, **kwargs):
    return run("git", *args, **kwargs)


def valid_branch(name):
    require(len(name) <= 64 and re.fullmatch(r"feature/[a-z0-9]+(?:[_-][a-z0-9]+)*", name),
            "Expected feature/create_homepage style branch (64 characters max).")


def current():
    return git("symbolic-ref", "--quiet", "--short", "HEAD")


def hook(action, args):
    branch = current()
    valid_branch(branch)
    if action == "commit-msg":
        lines = Path(args[0]).read_text().splitlines()
        require(len(lines) == 1 and 1 <= len(lines[0]) <= 72 and lines[0].strip() == lines[0]
                and lines[0].isprintable() and any(c.isalpha() for c in lines[0]),
                "Describe the change in one line of 1–72 characters.")
    elif action == "pre-push":
        require(args[0] == "origin", "Only push to origin.")
        ref = "refs/heads/" + branch
        for line in sys.stdin:
            local, oid, remote, old = line.split()
            require(local == remote == ref and oid == git("rev-parse", "HEAD"),
                    "Only push the checked-out feature branch to its matching ref.")
            if old.strip("0"):
                git("merge-base", "--is-ancestor", old, oid)


def hooks(install=False):
    expected = str(CONTROL / ".githooks")
    configured = git("config", "--get", "core.hooksPath", allowed=(0, 1))
    for name in HOOKS:
        require(os.access(Path(expected) / name, os.X_OK), f"Missing executable {name}.")
    if install and not configured:
        folder = Path(git("rev-parse", "--git-path", "hooks"))
        require(not any(not p.name.endswith(".sample") and os.access(p, os.X_OK)
                        for p in folder.glob("*")), "Review existing Git hooks before installing.")
        git("config", "--local", "core.hooksPath", expected)
        configured = git("config", "--get", "core.hooksPath")
    require(configured == expected, "Install .githooks first. Preserve any existing hooks.")


def check_repo(repo):
    root = Path(git("rev-parse", "--show-toplevel")).resolve()
    require(root == Path.cwd() and (root / ".git").is_dir(),
            "Expected the root of a standalone Git clone.")
    require(Path(git("rev-parse", "--absolute-git-dir")) == root / ".git"
            and not (root / ".git").is_symlink(), "Expected local Git metadata.")
    valid = {prefix + repo + suffix for suffix in ("", ".git")
             for prefix in ("https://github.com/", "git@github.com:", "ssh://git@github.com/")}
    for flags in [(), ("--push",)]:
        require(git("remote", "get-url", "--all", *flags, "origin") in valid,
                "Use a GitHub origin matching repositories.json.")


def start(branch):
    valid_branch(branch)
    require(current() == "main", "Start on main.")
    git("fetch", "--no-tags", "origin", "refs/heads/main:refs/remotes/origin/main")
    git("merge-base", "--is-ancestor", "main", "origin/main")
    require(not git("ls-remote", "--heads", "origin", "refs/heads/" + branch),
            "Feature branch already exists remotely.")
    git("switch", "--no-track", "-c", branch, "origin/main")


def publish(branch, key, repo):
    valid_branch(branch)
    issue_key(key)
    require(current() == branch, "Wrong feature branch.")
    sha = git("rev-parse", "HEAD")
    title = git("log", "-1", "--format=%s")
    git("push", "--no-follow-tags", "origin", f"refs/heads/{branch}:refs/heads/{branch}")
    target = ("--repo", "github.com/" + repo, "--base", "main", "--head", branch)

    def existing():
        rows = json.loads(run("gh", "pr", "list", *target, "--state", "open",
                              "--json", "url,headRefName,baseRefName,headRefOid,isCrossRepository,isDraft"))
        matches = [row for row in rows if row["isCrossRepository"] is False
                   and row["headRefName"] == branch and row["baseRefName"] == "main"]
        if not matches:
            return None
        require(len(matches) == 1 and matches[0]["headRefOid"] == sha, "PR head not verified.")
        require(matches[0]["isDraft"] is False, "Draft PR is not ready for review.")
        return review_url(matches[0]["url"], repo)

    url = existing()
    if not url:
        created = review_url(run("gh", "pr", "create", *target, "--title", f"{key} {title}",
                                 "--body", f"Implements {key}."), repo)
        url = existing()
        require(url == created, "Could not verify created PR. Inspect before retry.")
    print(url)


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init")
    actions.add_parser("install").add_argument("alias")
    prep = actions.add_parser("start")
    prep.add_argument("alias")
    prep.add_argument("branch")
    pub = actions.add_parser("publish")
    pub.add_argument("alias")
    pub.add_argument("--checkout", type=Path, required=True)
    pub.add_argument("branch")
    pub.add_argument("key")
    for name in HOOKS:
        actions.add_parser(name).add_argument("args", nargs="*")
    opts = parser.parse_args()
    if opts.action in HOOKS:
        hook(opts.action, opts.args)
        return
    require(Path.cwd() == CONTROL, "Run at the control repository root.")
    # Never inherit a Git invocation's alternate checkout, index or configuration.
    for name in list(os.environ):
        if name.startswith("GIT_") and name != "GIT_ALLOW_PROTOCOL":
            del os.environ[name]
    if opts.action == "init":
        require(not git("ls-files", "--", ".env"), "Untrack .env before adding credentials.")
        git("check-ignore", ".env")
        initialize()
        return
    checkout, repo = target(opts.alias)
    if opts.action == "publish":
        require(checkout == opts.checkout, "Checkout changed since preparation.")
    os.chdir(checkout)
    check_repo(repo)
    hooks(opts.action == "install")
    if opts.action != "install":
        require(not git("status", "--porcelain"), "Expected a clean working tree.")
    if opts.action == "publish":
        publish(opts.branch, opts.key, repo)
    else:
        if opts.action == "start":
            start(opts.branch)
        print(checkout)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        sys.exit(str(exc) if type(exc) is ValueError else "Check prerequisites and service response.")
