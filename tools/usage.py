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


def write_snapshot(path, repository, task, description, role, source, snapshot):
    """Replace a role's measurement and refresh shares across the repository."""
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

    rows = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames != list(COLUMNS):
                raise ValueError("Unexpected CSV header.")
            for old in reader:
                if None in old or None in old.values() or old["repository"] != repository:
                    raise ValueError("Invalid row or different repository.")
                if any(old[key] != row[key] for key in KEY):
                    rows.append(old)
    rows.append(row)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread", default=os.environ.get("CODEX_THREAD_ID"), type=UUID)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--start", type=timestamp)
    origin.add_argument("--snapshot", type=json.loads, help="Measured JSON object supplied by a role")
    parser.add_argument("--end", type=timestamp, default=datetime.now(timezone.utc))
    parser.add_argument("--csv", type=Path, help="Repository usage.csv to update")
    parser.add_argument("--task", help="Stable task key")
    parser.add_argument("--description")
    parser.add_argument("--role", choices=("dev", "writer", "manager"))
    parser.add_argument("--source", default="Codex")
    parser.add_argument("--repository", help="Defaults to the CSV parent directory name")
    args = parser.parse_args()
    if args.csv and not (args.task and args.description and args.role):
        parser.error("Supply --task, --description and --role with --csv.")
    if args.start is None and not (args.csv and isinstance(args.snapshot, dict)):
        parser.error("Supply --csv and a JSON object with --snapshot.")
    try:
        result = args.snapshot
        if args.start:
            if not args.thread:
                parser.error("Supply --thread or CODEX_THREAD_ID.")
            root = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"
            matches = list(root.glob(f"**/*-{args.thread}.jsonl"))
            if len(matches) != 1 or matches[0].is_symlink():
                parser.error("Usage unavailable. Expected one local Codex session.")
            with matches[0].open(encoding="utf-8") as file:
                result = measure(file, args.start, args.end)
        if args.csv:
            write_snapshot(args.csv, args.repository or args.csv.resolve().parent.name,
                           args.task, args.description, args.role, args.source, result)
        else:
            print(json.dumps(result))
    except (OSError, KeyError, TypeError, AttributeError, ValueError, csv.Error) as exc:
        if args.csv:
            parser.error(f"CSV update failed. Check measurement, snapshot and file ({type(exc).__name__}).")
        parser.error("Usage unavailable. Check session, interval, baseline and counter continuity.")


if __name__ == "__main__":
    main()
