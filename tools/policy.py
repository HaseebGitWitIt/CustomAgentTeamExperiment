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
                default = str(CONTROL.parent / (CONTROL.name + "Implementations")) if key == "WORKSPACE_ROOT" else ""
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


PLACEHOLDER = "example/web-app"


def repository_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", name)
            and ".." not in name and not name.lower().endswith((".", ".git")),
            "Expected a bare GitHub repository name like weather-app.")
    return name


def description_repository(description):
    """Read only standalone lines of plain text or top-level ADF paragraphs."""
    lines = []
    if isinstance(description, str):
        fence = None
        for line in description.splitlines():
            marker = re.match(r"^\s*(`{3,}|~{3,})", line)
            if fence:
                if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                    fence = None
            elif marker:
                fence = marker[1]
            else:
                lines.append(line)
    elif isinstance(description, dict) and description.get("type") == "doc":
        for block in description.get("content", []):
            if block.get("type") != "paragraph":
                continue
            parts = []
            for node in block.get("content", []):
                if node.get("type") == "text":
                    parts.append(node["text"])
                elif node.get("type") == "hardBreak":
                    parts.append("\n")
                else:
                    # Never splice text around a mention, card or other non-text node.
                    parts.append("\ufffc")
            lines.extend("".join(parts).splitlines())
    candidates = [line.strip(" \t") for line in lines if re.match(r"^\s*Repository\s*[:=]", line, re.I)]
    require(len(candidates) == 1, "Expected exactly one Repository: weather-app line.")
    match = re.fullmatch(r"Repository:[ \t]+(\S+)", candidates[0])
    require(match, "Use a standalone Repository: weather-app line.")
    return repository_name(match[1])


def registry():
    path = CONTROL / "repositories.json"
    require(path.is_file() and not path.is_symlink(), "Expected a regular repositories.json.")
    try:
        data = json.loads(path.read_text(), object_pairs_hook=unique_keys)
    except (OSError, json.JSONDecodeError, UnicodeError):
        raise ValueError("Check repositories.json.") from None
    require(isinstance(data, dict), "Expected a repository registry.")
    for alias, entry in data.items():
        repository_name(alias)
        require(isinstance(entry, dict) and set(entry) == {"path", "github"},
                "Expected path and github for each repository.")
        repo = entry["github"]
        require(isinstance(repo, str) and re.fullmatch(r"[A-Za-z0-9-]+/[^/]+", repo),
                "Set github to owner/repo.")
        repository_name(repo.split("/")[1])
        relative = entry["path"]
        require(isinstance(relative, str) and relative and relative.isprintable()
                and "\\" not in relative and all(part not in ("", ".", "..", ".git")
                                                for part in relative.split("/")),
                "Expected a relative checkout path.")
    return data


def checkout_path(data, alias, relative):
    root = Path(setting("WORKSPACE_ROOT"))
    require(root.is_absolute() and root.is_dir() and root.resolve() == root,
            "Set WORKSPACE_ROOT to an absolute directory without symlinks.")
    checkout = root / relative
    require(root in checkout.parents and ".." not in checkout.parts and checkout != CONTROL
            and CONTROL not in checkout.parents and checkout not in CONTROL.parents,
            "Use a separate checkout below WORKSPACE_ROOT.")
    for item in (checkout, *checkout.parents):
        if item == root:
            break
        require(not item.is_symlink(), "Checkout path must not contain symlinks.")
    require(checkout.resolve() == checkout, "Unexpected checkout path.")
    proposed = Path(relative.casefold())
    for other, entry in data.items():
        if other == alias:
            continue
        path = Path(entry["path"].casefold())
        require(other.casefold() != alias.casefold() and path != proposed
                and proposed not in path.parents and path not in proposed.parents,
                "Conflicting alias or checkout path in repositories.json.")
    return checkout


def target(alias):
    data = registry()
    require(isinstance(alias, str) and alias in data, "Unknown repository alias.")
    entry = data[alias]
    require(entry["github"].lower() != PLACEHOLDER, "Replace the placeholder through approved preparation.")
    checkout = checkout_path(data, alias, entry["path"])
    require(checkout.is_dir(), "Expected a prepared checkout.")
    return checkout, entry["github"]


def review_url(value, repo):
    prefix = f"https://github.com/{repo}/pull/"
    require(isinstance(value, str) and re.fullmatch(re.escape(prefix) + "[1-9][0-9]*", value),
            "Expected a PR URL for the selected repository.")
    return value
