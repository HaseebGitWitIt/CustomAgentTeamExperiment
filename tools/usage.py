"""Measure local Codex usage or import role snapshots into a repository CSV."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

MAX_COPILOT_REPORT_BYTES = 5 * 1024 * 1024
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


def _unique_json_object(pairs):
    """Reject duplicate names instead of silently accepting the last value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def _counter(value, label):
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid Copilot counter: {label}")
    return value


def _copilot_usage(model_metrics, label):
    if not isinstance(model_metrics, dict) or not model_metrics:
        raise ValueError(f"Missing Copilot model metrics: {label}")
    result = {}
    for model, detail in model_metrics.items():
        if not isinstance(model, str) or not model.strip() or not isinstance(detail, dict):
            raise ValueError(f"Invalid Copilot model entry: {label}")
        usage = detail.get("usage")
        if not isinstance(usage, dict):
            raise ValueError(f"Missing Copilot usage counters: {label}.{model}")
        counts = {}
        for field in ("inputTokens", "outputTokens"):
            if field not in usage:
                raise ValueError(f"Incomplete Copilot counters: {label}.{model}.{field}")
            counts[field] = _counter(usage[field], f"{label}.{model}.{field}")
        for field in ("cacheReadTokens", "reasoningTokens"):
            counts[field] = (_counter(usage[field], f"{label}.{model}.{field}")
                             if field in usage else None)
        if counts["cacheReadTokens"] is not None and counts["cacheReadTokens"] > counts["inputTokens"]:
            raise ValueError(f"Copilot cache reads exceed input: {label}.{model}")
        if counts["reasoningTokens"] is not None and counts["reasoningTokens"] > counts["outputTokens"]:
            raise ValueError(f"Copilot reasoning exceeds output: {label}.{model}")
        result[model] = counts
    return result


def _sum_model_counts(per_model, field, optional=False):
    values = [counts[field] for counts in per_model.values()]
    if optional and any(value is None for value in values):
        return None
    if any(value is None for value in values):
        return None
    return sum(values)


def _check_copilot_token_details(token_details, totals):
    """Cross-check the report's session token breakdown against model totals."""
    if not isinstance(token_details, dict):
        raise ValueError("Missing Copilot session token details.")
    for field in ("input", "output"):
        detail = token_details.get(field)
        if not isinstance(detail, dict) or "tokenCount" not in detail:
            raise ValueError(f"Missing Copilot token detail: {field}")
        _counter(detail["tokenCount"], f"tokenDetails.{field}.tokenCount")
    cache_detail = token_details.get("cache_read")
    if "cache_read" in token_details:
        if not isinstance(cache_detail, dict) or "tokenCount" not in cache_detail:
            raise ValueError("Invalid Copilot cache-read token detail.")
        _counter(cache_detail["tokenCount"], "tokenDetails.cache_read.tokenCount")
    cache_write = token_details.get("cache_write")
    if "cache_write" in token_details:
        if not isinstance(cache_write, dict) or "tokenCount" not in cache_write:
            raise ValueError("Invalid Copilot cache-write token detail.")
        _counter(cache_write["tokenCount"], "tokenDetails.cache_write.tokenCount")

    cache_read = (cache_detail["tokenCount"] if cache_detail is not None else
                  totals["cached_input_tokens"])
    if (totals["cached_input_tokens"] is not None and cache_read is not None
            and cache_read != totals["cached_input_tokens"]):
        raise ValueError("Ambiguous Copilot cache-read totals.")
    if (cache_read is not None
            and totals["input_tokens"] != token_details["input"]["tokenCount"] + cache_read):
        raise ValueError("Ambiguous or incomplete Copilot input totals.")
    if totals["output_tokens"] != token_details["output"]["tokenCount"]:
        raise ValueError("Ambiguous or incomplete Copilot output totals.")
    return cache_read


def copilot_snapshot(report, agent_name):
    """Validate a final report and map one explicitly selected agent slice.

    The top-level modelMetrics are the session totals. agentMetrics are checked
    as a partition of those totals. Only the requested agent is returned, so a
    session report can provide disjoint role snapshots without double counting.
    """
    if not isinstance(report, dict):
        raise ValueError("Copilot usage report must be a JSON object.")
    if not isinstance(agent_name, str) or not agent_name.strip():
        raise ValueError("Supply the exact Copilot agent name.")
    models = _copilot_usage(report.get("modelMetrics"), "modelMetrics")
    agents = report.get("agentMetrics")
    if not isinstance(agents, dict) or "main" not in agents:
        raise ValueError("Missing Copilot main-agent metrics.")
    agent_models = {}
    for agent, detail in agents.items():
        if not isinstance(agent, str) or not agent.strip() or not isinstance(detail, dict):
            raise ValueError("Invalid Copilot agent entry.")
        agent_models[agent] = _copilot_usage(detail.get("modelMetrics"), f"agentMetrics.{agent}")
    if agent_name not in agent_models:
        raise ValueError(f"Copilot agent not found: {agent_name}")

    model_names = set(models)
    if any(set(by_model) - model_names for by_model in agent_models.values()):
        raise ValueError("Copilot agent metrics contain an unreported model.")

    fields = ("inputTokens", "outputTokens", "cacheReadTokens", "reasoningTokens")
    for field in fields:
        aggregate = _sum_model_counts(models, field, optional=field in ("cacheReadTokens", "reasoningTokens"))
        for model in model_names:
            agent_values = [by_model.get(model, {}).get(field) for by_model in agent_models.values()]
            if field in ("cacheReadTokens", "reasoningTokens") and (
                    aggregate is None or any(value is None for value in agent_values)):
                if aggregate is not None or any(value is not None for value in agent_values):
                    raise ValueError(f"Incomplete Copilot agent counter: {field}")
                continue
            if any(value is None for value in agent_values) or sum(agent_values) != models[model][field]:
                raise ValueError(f"Ambiguous Copilot model/agent totals: {model}.{field}")

    session_counts = {
        "input_tokens": _sum_model_counts(models, "inputTokens"),
        "cached_input_tokens": _sum_model_counts(models, "cacheReadTokens", optional=True),
        "output_tokens": _sum_model_counts(models, "outputTokens"),
        REASONING: _sum_model_counts(models, "reasoningTokens", optional=True),
    }
    if (session_counts["cached_input_tokens"] is not None
            and session_counts["cached_input_tokens"] > session_counts["input_tokens"]):
        raise ValueError("Copilot cache reads exceed total input.")
    if (session_counts[REASONING] is not None
            and session_counts[REASONING] > session_counts["output_tokens"]):
        raise ValueError("Copilot reasoning exceeds total output.")
    _check_copilot_token_details(report.get("tokenDetails"), session_counts)

    selected_models = agent_models[agent_name]
    counts = {
        "input_tokens": _sum_model_counts(selected_models, "inputTokens"),
        "cached_input_tokens": _sum_model_counts(selected_models, "cacheReadTokens", optional=True),
        "output_tokens": _sum_model_counts(selected_models, "outputTokens"),
        REASONING: _sum_model_counts(selected_models, "reasoningTokens", optional=True),
    }
    if (counts["cached_input_tokens"] is not None
            and counts["cached_input_tokens"] > counts["input_tokens"]):
        raise ValueError(f"Copilot cache reads exceed input for agent {agent_name}.")
    if counts[REASONING] is not None and counts[REASONING] > counts["output_tokens"]:
        raise ValueError(f"Copilot reasoning exceeds output for agent {agent_name}.")

    start = report.get("sessionStartTime")
    if "sessionStartTime" in report:
        try:
            start = timestamp(start).isoformat()
        except (AttributeError, TypeError, ValueError):
            raise ValueError("Invalid Copilot sessionStartTime.") from None
    else:
        start = UNKNOWN
    # The report exposes sessionStartTime but no session end timestamp. API
    # duration is not wall-clock elapsed time and is not used as a cutoff.
    return {
        "model": ", ".join(sorted(selected_models)),
        "from": start,
        "through": UNKNOWN,
        "input_tokens": counts["input_tokens"],
        "cached_input_tokens": counts["cached_input_tokens"],
        "output_tokens": counts["output_tokens"],
        REASONING: counts[REASONING],
        "total_tokens": counts["input_tokens"] + counts["output_tokens"],
    }


def load_copilot_report(path, agent_name):
    """Read one bounded, local Copilot CLI final JSON report."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Refusing a symbolic link for the Copilot report.")
    if path.stat().st_size > MAX_COPILOT_REPORT_BYTES:
        raise ValueError("Copilot usage report is too large.")
    with path.open(encoding="utf-8") as file:
        report = json.load(file, object_pairs_hook=_unique_json_object)
    return copilot_snapshot(report, agent_name)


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
    origin.add_argument("--copilot-usage-file", type=Path,
                        help="Import a local Copilot CLI --usage-output-file JSON report")
    parser.add_argument("--copilot-agent",
                        help="Exact agentMetrics key to import with --copilot-usage-file")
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
    if args.copilot_usage_file and not args.copilot_agent:
        parser.error("Supply --copilot-agent with --copilot-usage-file.")
    if args.copilot_agent and not args.copilot_usage_file:
        parser.error("--copilot-agent is only valid with --copilot-usage-file.")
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
    if args.snapshot is not None and not isinstance(args.snapshot, dict):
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
        elif args.copilot_usage_file:
            result = load_copilot_report(args.copilot_usage_file, args.copilot_agent)
        if args.csv:
            source = (f"Copilot CLI agent={args.copilot_agent}"
                      if args.copilot_usage_file else args.source)
            write_snapshot(args.csv, repository, args.task, args.description, args.role[0], source, result)
        else:
            print(json.dumps(result))
    except (OSError, KeyError, TypeError, AttributeError, ValueError, csv.Error) as exc:
        if args.csv:
            if args.copilot_usage_file and isinstance(exc, ValueError):
                parser.error(f"Copilot usage report rejected: {exc}")
            parser.error(f"CSV update failed. Check measurement, snapshot and file ({type(exc).__name__}).")
        parser.error("Usage unavailable. Check session, interval, baseline and counter continuity.")


if __name__ == "__main__":
    main()
