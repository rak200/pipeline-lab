#!/usr/bin/env python3
"""Read a lab run's timings back from the GitHub API.

Usage: scripts/collect.py <run-id> [--repo owner/name]

For every job of the run it records the queue (created -> started), the job's duration, each
step's duration, the phases of `Initialize containers` read off the job log (pull, start, health
wait), and the probe's `LAB_RESULT` line. It writes the raw records to results/<run-id>.json and
prints one Markdown table per measurement, aggregated per configuration (median, min-max).

Job names are expected as `<configuration> (<repetition>)`.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z\s?(.*)$")
NAME = re.compile(r"^(?P<config>.+?) \((?P<rep>[^)]+)\)$")


def gh(*args: str) -> str:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=True)
    return done.stdout


def when(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seconds(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return round((end - start).total_seconds(), 2)


def log_lines(text: str):
    """Yield (timestamp, message) for every timestamped line of a job log."""
    for raw in text.splitlines():
        m = STAMP.match(raw.lstrip("\ufeff"))
        if not m:
            continue
        frac = (m.group(2) or "0")[:6].ljust(6, "0")
        yield datetime.fromisoformat(f"{m.group(1)}.{frac}+00:00"), m.group(3)


def container_phases(text: str) -> dict[str, float | None]:
    """Split `Initialize containers` into pull, start and health wait, from the log's commands."""
    first_pull = first_create = last_start = last_healthy = None
    for ts, msg in log_lines(text):
        if "/docker pull " in msg and first_pull is None:
            first_pull = ts
        elif ("/docker create " in msg or "/docker run " in msg) and first_create is None:
            first_create = ts
        elif "/docker start " in msg:
            last_start = ts
        elif "is healthy" in msg:
            last_healthy = ts
    return {
        "pull_s": seconds(first_pull, first_create),
        "health_wait_s": seconds(last_start, last_healthy),
    }


def probe_result(text: str) -> dict | None:
    for _, msg in log_lines(text):
        if msg.startswith("LAB_RESULT "):
            data = json.loads(msg[len("LAB_RESULT "):])
            # PHP encodes an empty array as a list; a job without services probes no engine.
            if not data.get("engines"):
                data["engines"] = {}
            return data
    return None


def step_seconds(steps: list[dict], prefix: str) -> float | None:
    for step in steps:
        if step["name"].startswith(prefix):
            return seconds(when(step.get("started_at")), when(step.get("completed_at")))
    return None


def collect(repo: str, run_id: str) -> list[dict]:
    jobs = [
        json.loads(line)
        for line in gh("api", "--paginate", f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100",
                       "--jq", ".jobs[] | tojson").splitlines()
        if line.strip()
    ]
    records = []
    for job in jobs:
        m = NAME.match(job["name"])
        log = gh("api", "--allow-escape-sequences", f"repos/{repo}/actions/jobs/{job['id']}/logs")
        steps = job.get("steps", [])
        record = {
            "job": job["name"],
            "config": m.group("config") if m else job["name"],
            "rep": m.group("rep") if m else None,
            "conclusion": job.get("conclusion"),
            "runner": job.get("runner_name"),
            "queue_s": seconds(when(job.get("created_at")), when(job.get("started_at"))),
            "job_s": seconds(when(job.get("started_at")), when(job.get("completed_at"))),
            "init_containers_s": step_seconds(steps, "Initialize containers"),
            "setup_php_s": step_seconds(steps, "Run shivammathur/setup-php"),
            "probe_s": step_seconds(steps, "probe"),
            "stop_containers_s": step_seconds(steps, "Stop containers"),
            **container_phases(log),
            "probe": probe_result(log),
        }
        records.append(record)
    return records


def spread(values: list[float]) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "—"
    med = statistics.median(values)
    return f"{med:g} ({min(values):g}–{max(values):g})" if len(values) > 1 else f"{med:g}"


def tables(records: list[dict]) -> str:
    configs: dict[str, list[dict]] = {}
    for r in records:
        configs.setdefault(r["config"], []).append(r)
    out = ["| configuration | n | queue s | job s | init containers s | pull s | health wait s | setup-php s |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, rs in configs.items():
        ok = [r for r in rs if r["conclusion"] == "success"]
        out.append(
            f"| {name} | {len(ok)}/{len(rs)} | {spread([r['queue_s'] for r in ok])} | {spread([r['job_s'] for r in ok])} "
            f"| {spread([r['init_containers_s'] for r in ok])} | {spread([r['pull_s'] for r in ok])} "
            f"| {spread([r['health_wait_s'] for r in ok])} | {spread([r['setup_php_s'] for r in ok])} |"
        )
    out += ["", "| configuration | engine | connect ms | SELECT ? µs (median) | 500 inserts, one transaction, ms | 100 inserts, autocommit, ms |",
            "| --- | --- | --- | --- | --- | --- |"]
    for name, rs in configs.items():
        engines = sorted({e for r in rs if r["probe"] for e in r["probe"]["engines"]})
        for engine in engines:
            rows = [r["probe"]["engines"][engine] for r in rs
                    if r["probe"] and engine in r["probe"]["engines"] and "error" not in r["probe"]["engines"][engine]]
            out.append(
                f"| {name} | {engine} | {spread([x['connect_ms'] for x in rows])} | {spread([x['select_us_median'] for x in rows])} "
                f"| {spread([x['insert500_tx_ms'] for x in rows])} | {spread([x['insert100_autocommit_ms'] for x in rows])} |"
            )
    drivers = sorted({", ".join(r["probe"]["drivers"]) for r in records if r["probe"]})
    php = sorted({r["probe"]["php"] for r in records if r["probe"]})
    errors = sorted({f"{r['config']}: {e}: {row['error']}" for r in records if r["probe"]
                     for e, row in r["probe"]["engines"].items() if "error" in row})
    out += ["", f"PHP: {', '.join(php) or '—'}. PDO drivers: {' / '.join(drivers) or '—'}."]
    if errors:
        out += ["", "Errors:", *[f"- {e}" for e in errors]]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--repo", default="rak200/pipeline-lab")
    args = parser.parse_args()
    records = collect(args.repo, args.run_id)
    Path("results").mkdir(exist_ok=True)
    Path(f"results/{args.run_id}.json").write_text(json.dumps(records, indent=2) + "\n")
    print(tables(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
