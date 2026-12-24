"""Shared input checks. Keep external values out of error messages."""
import json
import os
import re
from pathlib import Path


CONTROL = Path(__file__).resolve().parents[1]
ENV = CONTROL / ".env"
KEYS = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "WORKSPACE_ROOT", "GH_TOKEN")


def initialize():
    try:
        with os.fdopen(os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            for key in KEYS:
                default = str(CONTROL.parent) if key == "WORKSPACE_ROOT" else ""
                file.write(f"{key}={default}\n")
    except FileExistsError:
        pass


def setting(name):
    # Parse literal values only. Never evaluate the file as shell code.
    try:
        require(ENV.is_file() and not ENV.is_symlink() and ENV.stat().st_mode & 0o077 == 0,
                "Use a private regular .env file (chmod 600 .env).")
        values = {}
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            require(sep and key in KEYS and key not in values, "Invalid or duplicate setting in .env.")
            values[key] = value.strip()
    except (OSError, UnicodeError):
        raise ValueError("Check the checkout's .env file.") from None
    require(values.get(name), f"Fill in {name} in .env.")
    return values[name]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def issue_key(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*", value),
            "Expected a Jira key like APP-123.")
    return value


def unique_keys(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "Duplicate key in repositories.json.")
    return data


def target(alias):
    require(isinstance(alias, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", alias),
            "Invalid repository alias.")
    try:
        data = json.loads((CONTROL / "repositories.json").read_text(), object_pairs_hook=unique_keys)
    except (OSError, json.JSONDecodeError, UnicodeError):
        raise ValueError("Check repositories.json.") from None
    require(isinstance(data, dict) and alias in data, "Unknown repository alias.")
    entry = data[alias]
    require(isinstance(entry, dict) and set(entry) == {"path", "github"},
            "Expected path and github for the selected repository.")
    repo, path = entry["github"], entry["path"]
    require(isinstance(repo, str) and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", repo),
            "Set github to owner/repo.")
    require(isinstance(path, str) and path and not Path(path).is_absolute()
            and ".." not in Path(path).parts, "Expected a relative checkout path.")
    root = Path(setting("WORKSPACE_ROOT"))
    require(root.is_absolute() and root.is_dir(), "Set WORKSPACE_ROOT to an absolute directory.")
    root = root.resolve()
    checkout = root / path
    require(checkout.is_dir() and checkout.resolve() == checkout and root in checkout.parents
            and checkout != CONTROL and CONTROL not in checkout.parents and checkout not in CONTROL.parents,
            "Use a separate checkout below WORKSPACE_ROOT without symlinks.")
    return checkout, repo


def review_url(value, repo):
    prefix = f"https://github.com/{repo}/pull/"
    require(isinstance(value, str) and re.fullmatch(re.escape(prefix) + "[1-9][0-9]*", value),
            "Expected a PR URL for the selected repository.")
    return value
