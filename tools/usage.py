"""Measure local Codex usage or record role snapshots in a repository CSV."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
REASONING = "reasoning_output_tokens"
UNKNOWN = "unavailable"
PENDING = "pending"
ROLES = ("manager", "dev", "writer")
KEY = ("repository", "task", "role")
COLUMNS = ("repository", "task", "description", "role", "source", "model", "from", "through",
           *FIELDS[:-1], REASONING, "total_tokens", "repository_share_pct", "cache_hit_pct")


def timestamp(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Supply a timezone with each timestamp.")
    return instant.astimezone(timezone.utc)


def measure(lines, start, end):
    """Include observations from start through end, using the preceding baseline."""
    if end < start:
        raise ValueError("End precedes start.")
    baseline = previous = cutoff = created = None
    model = UNKNOWN
    models = {}
    reliable_reasoning = True
    for line in lines:
        if not any(marker in line for marker in ('"token_count"', '"session_meta"', '"turn_context"')):
            continue
        event = json.loads(line)
        if event.get("type") == "turn_context":
            if timestamp(event["timestamp"]) <= end:
                model = event["payload"].get("model") or UNKNOWN
            continue
        if event.get("type") == "session_meta":
            if created is None:
                created = timestamp(event["timestamp"])
            continue
        if event.get("type") != "event_msg" or event["payload"].get("type") != "token_count":
            continue
        when = timestamp(event["timestamp"])
        if when > end:
            continue
        info = event["payload"].get("info")
        if when < start:
            baseline = info and info.get("total_token_usage")
            continue
        usage = info and info.get("total_token_usage")
        if not usage:
            raise ValueError("Missing usage counters.")
        if baseline is None:
            if created is None or created < start or usage != info.get("last_token_usage"):
                raise ValueError("Missing pre-task baseline.")
            baseline = dict.fromkeys((*FIELDS, REASONING), 0)
        prior = previous or baseline
        if usage["total_tokens"] > prior["total_tokens"]:
            models[model] = None
        if (type(prior.get(REASONING)) is not int or type(usage.get(REASONING)) is not int
                or not 0 <= prior[REASONING] <= usage[REASONING]):
            reliable_reasoning = False
        for key in FIELDS:
            if type(usage[key]) is not int or type(prior[key]) is not int or usage[key] < prior[key] or prior[key] < 0:
                raise ValueError("Invalid or reset usage counter.")
        if cutoff and when < cutoff:
            raise ValueError("Unordered usage events.")
        cutoff, previous = when, usage
    if cutoff is None:
        raise ValueError("No usage observations in interval.")
    counts = {key: previous[key] - baseline[key] for key in FIELDS}
    counts[REASONING] = previous[REASONING] - baseline[REASONING] if reliable_reasoning else None
    return {"from": start.isoformat(), "through": cutoff.isoformat(),
            "model": ", ".join(models) or UNKNOWN, **counts}


def percentage(part, total):
    if part == UNKNOWN or total == UNKNOWN or not int(total):
        return UNKNOWN
    return f"{100 * int(part) / int(total):.2f}"


def read_rows(path, repository):
    if path.is_symlink():
        raise ValueError("Refusing a symbolic link for usage.csv.")
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if reader.fieldnames != list(COLUMNS):
            raise ValueError("Unexpected CSV header.")
        rows = list(reader)
    seen = set()
    for row in rows:
        if None in row or None in row.values() or row["repository"] != repository:
            raise ValueError("Invalid row or different repository.")
        key = tuple(row[k] for k in KEY)
        if key in seen:
            raise ValueError("Duplicate task role.")
        seen.add(key)
        for field in (*FIELDS, REASONING):
            if row[field] != UNKNOWN and not row[field].isdecimal():
                raise ValueError(f"Invalid {field}")
    return rows


def save_rows(path, rows):
    total = sum(int(item["total_tokens"]) for item in rows if item["total_tokens"] != UNKNOWN)
    for item in rows:
        item["repository_share_pct"] = percentage(item["total_tokens"], total)
        item["cache_hit_pct"] = percentage(item["cached_input_tokens"], item["input_tokens"])

    temp = NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False)
    try:
        with temp as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        Path(temp.name).replace(path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def task_rows(rows, task, description):
    selected = {row["role"]: row for row in rows if row["task"] == task}
    if any(row["description"] != description for row in selected.values()):
        raise ValueError("Task key already has a different description.")
    return selected


def initialize(path, repository, task, description, roles):
    """Fill missing roles without resetting measurements on a retry."""
    rows = read_rows(path, repository)
    existing = task_rows(rows, task, description)
    missing = [role for role in roles if role not in existing]
    if missing:
        for role in missing:
            row = dict.fromkeys(COLUMNS, UNKNOWN)
            row.update(repository=repository, task=task, description=description,
                       role=role, source=PENDING)
            rows.append(row)
        save_rows(path, rows)


def check_task(path, repository, task, description, roles):
    """Validate the requested roles and any additional roles already started."""
    rows = task_rows(read_rows(path, repository), task, description)
    missing = [role for role in roles if role not in rows]
    pending = [role for role, row in rows.items() if row["source"] in ("", PENDING)]
    if missing or pending:
        raise ValueError(f"Missing roles: {', '.join(missing) or 'none'}. "
                         f"Pending roles: {', '.join(pending) or 'none'}.")
    measured = [int(row["total_tokens"]) for row in rows.values() if row["total_tokens"] != UNKNOWN]
    gaps = [role for role, row in rows.items() if row["total_tokens"] == UNKNOWN]
    return {"task": task, "measured_roles": len(measured), "roles": len(rows),
            "total_tokens": sum(measured) if measured else UNKNOWN, "unavailable_roles": gaps}


def write_snapshot(path, repository, task, description, role, source, snapshot):
    """Replace a role's measurement and refresh shares across the repository."""
    if not source.strip() or source == PENDING:
        raise ValueError("Supply a source for the snapshot.")
    row = dict(repository=repository, task=task, description=description, role=role,
               source=source, model=snapshot.get("model") or UNKNOWN)
    for field in ("from", "through"):
        value = snapshot.get(field)
        row[field] = timestamp(value).isoformat() if value and value != UNKNOWN else UNKNOWN
    for field in (*FIELDS, REASONING):
        value = snapshot.get(field)
        if value is None or value == UNKNOWN:
            row[field] = UNKNOWN
        elif type(value) is int and value >= 0:
            row[field] = str(value)
        else:
            raise ValueError(f"Invalid {field}")

    rows = [old for old in read_rows(path, repository) if any(old[key] != row[key] for key in KEY)]
    rows.append(row)
    save_rows(path, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread", type=UUID)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--start", type=timestamp)
    origin.add_argument("--snapshot", type=json.loads, help="Measured JSON object supplied by a role")
    origin.add_argument("--init", action="store_true", help="Add pending rows for missing roles")
    origin.add_argument("--check", action="store_true", help="Verify all expected roles have reported")
    parser.add_argument("--end", type=timestamp, default=datetime.now(timezone.utc))
    parser.add_argument("--csv", type=Path, help="Repository usage.csv to update")
    parser.add_argument("--task", help="Stable task key")
    parser.add_argument("--description")
    parser.add_argument("--role", choices=ROLES, action="append",
                        help="Repeat for a partial team with --init or --check. Default is all three roles.")
    parser.add_argument("--source", default="Codex")
    parser.add_argument("--repository", help="Defaults to the CSV parent directory name")
    args = parser.parse_args()
    if args.start is None and not args.csv:
        parser.error("Supply --csv for task reporting.")
    if args.csv and not (args.task and args.task.strip() and args.description and args.description.strip()):
        parser.error("Supply --task and --description with --csv.")
    if args.csv:
        if args.csv.is_symlink():
            parser.error("Refusing a symbolic link for usage.csv.")
        repository = args.repository or args.csv.absolute().parent.name
    if args.init or args.check:
        roles = tuple(dict.fromkeys(args.role or ROLES))
        try:
            if args.init:
                initialize(args.csv, repository, args.task, args.description, roles)
            else:
                print(json.dumps(check_task(args.csv, repository, args.task, args.description, roles)))
        except (OSError, ValueError, csv.Error) as exc:
            parser.error(f"Usage report failed: {exc}")
        return
    if args.csv and len(args.role or []) != 1:
        parser.error("Supply exactly one --role with a measurement.")
    if args.start is None and not isinstance(args.snapshot, dict):
        parser.error("Supply --csv and a JSON object with --snapshot.")
    try:
        result = args.snapshot
        if args.start:
            thread = args.thread or os.environ.get("CODEX_THREAD_ID")
            if not thread:
                parser.error("Supply --thread or CODEX_THREAD_ID.")
            root = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"
            matches = list(root.glob(f"**/*-{UUID(str(thread))}.jsonl"))
            if len(matches) != 1 or matches[0].is_symlink():
                parser.error("Usage unavailable. Expected one local Codex session.")
            with matches[0].open(encoding="utf-8") as file:
                result = measure(file, args.start, args.end)
        if args.csv:
            write_snapshot(args.csv, repository, args.task, args.description, args.role[0], args.source, result)
        else:
            print(json.dumps(result))
    except (OSError, KeyError, TypeError, AttributeError, ValueError, csv.Error) as exc:
        if args.csv:
            parser.error(f"CSV update failed. Check measurement, snapshot and file ({type(exc).__name__}).")
        parser.error("Usage unavailable. Check session, interval, baseline and counter continuity.")


if __name__ == "__main__":
    main()
