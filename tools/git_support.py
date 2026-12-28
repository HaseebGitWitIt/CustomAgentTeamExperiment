"""Git and gh operations shared by dev preparation and publication."""
import os
from pathlib import Path
import subprocess

from policy import CONTROL, require, setting

HOOKS = ("pre-commit", "commit-msg", "pre-push")


def run(*args, allowed=(0,)):
    env = None
    if args[0] == "gh" or args[:2] in (("git", "clone"), ("git", "fetch"), ("git", "ls-remote"), ("git", "push")):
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


def current():
    return git("symbolic-ref", "--quiet", "--short", "HEAD")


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
