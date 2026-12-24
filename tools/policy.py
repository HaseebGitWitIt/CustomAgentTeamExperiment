"""Shared input checks. Keep external values out of error messages."""
import os
import re
from pathlib import Path


ENV = Path(__file__).resolve().parents[1] / ".env"
KEYS = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "GITHUB_REPOSITORY", "GH_TOKEN")


def initialize():
    try:
        with os.fdopen(os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            for key in KEYS:
                file.write(key + "=\n")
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


def repository():
    repo = setting("GITHUB_REPOSITORY")
    require(re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", repo),
            "Set GITHUB_REPOSITORY to owner/repo.")
    return repo


def review_url(value):
    prefix = f"https://github.com/{repository()}/pull/"
    require(isinstance(value, str) and re.fullmatch(re.escape(prefix) + "[1-9][0-9]*", value),
            "Expected a PR URL for the configured repository.")
    return value
