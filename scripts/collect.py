#!/usr/bin/env python3
"""Read a lab run's timings back from the GitHub API.

Usage: scripts/collect.py <run-id> [--repo owner/name]

For every job of the run it records the queue (created -> started), the job's duration, the
duration of the steps that matter here, the phases of `Initialize containers` read off the job
log (pull, health wait, each service's start), the `LAB_WAIT` line of probe/wait.php (when each
engine answered) and the `LAB_RESULT` line of probe/probe.php. It writes the raw records to
results/<run-id>.json and prints Markdown tables aggregated per configuration: median (min-max).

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
SERVICE_GROUP = re.compile(r"^##\[group\]Starting (?P<service>\S+) service container")
ESCAPES = re.compile(r"\x1b\[[0-9;]*m")
# The probes name engines after their PDO driver; the workflows name services after the engine.
SERVICE_OF = {"mariadb": "mariadb", "pgsql": "postgres"}
STEPS = {
    "start_step_s": "start databases",
    "init_containers_s": "Initialize containers",
    "setup_php_s": "Run shivammathur/setup-php",
    "composer_install_s": "composer install",
    "wait_step_s": "wait for databases",
    "phpunit_s": "phpunit",
    "probe_s": "probe",
}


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
    for raw in ESCAPES.sub("", text).splitlines():
        m = STAMP.match(raw.lstrip("\ufeff"))
        if not m:
            continue
        frac = (m.group(2) or "0")[:6].ljust(6, "0")
        yield datetime.fromisoformat(f"{m.group(1)}.{frac}+00:00"), m.group(3)


def container_phases(text: str) -> dict:
    """Split `Initialize containers` into pull and health wait, and note when each service started."""
    first_pull = first_create = last_start = last_healthy = None
    service = None
    started: dict[str, datetime] = {}
    for ts, msg in log_lines(text):
        group = SERVICE_GROUP.match(msg)
        if group:
            service = group.group("service")
        if "/docker pull " in msg and first_pull is None:
            first_pull = ts
        elif ("/docker create " in msg or "/docker run " in msg) and first_create is None:
            first_create = ts
        elif "/docker start " in msg:
            last_start = ts
            if service and service not in started:
                started[service] = ts
        elif "service is healthy" in msg:
            last_healthy = ts
    return {
        "pull_s": seconds(first_pull, first_create),
        "health_wait_s": seconds(last_start, last_healthy),
        "service_started": {name: ts.isoformat() for name, ts in started.items()},
    }


def marked(text: str, marker: str) -> dict | None:
    for _, msg in log_lines(text):
        if msg.startswith(marker + " "):
            data = json.loads(msg[len(marker) + 1:])
            return data if isinstance(data, dict) else {}
    return None


def step_seconds(steps: list[dict], prefix: str) -> float | None:
    for step in steps:
        if step["name"].startswith(prefix):
            return seconds(when(step.get("started_at")), when(step.get("completed_at")))
    return None


def readiness(phases: dict, wait: dict | None, start: dict | None) -> dict:
    """Seconds from each engine's start to the moment it first answered.

    The start is the `LAB_START` line when a step started the containers itself (the time includes
    the pull), and otherwise the service's `docker start` in the log (it does not).
    """
    out = {}
    for engine, row in (wait or {}).items():
        if start and start.get(engine):
            started = when(start[engine])
        else:
            logged = phases["service_started"].get(SERVICE_OF.get(engine, engine))
            started = datetime.fromisoformat(logged) if logged else None
        if row.get("ready_at") and started:
            out[engine] = seconds(started, when(row["ready_at"]))
    return out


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
        phases = container_phases(log)
        wait = marked(log, "LAB_WAIT")
        start = marked(log, "LAB_START")
        probe = marked(log, "LAB_RESULT")
        if probe is not None and not probe.get("engines"):
            probe["engines"] = {}
        records.append({
            "job": job["name"],
            "config": m.group("config") if m else job["name"],
            "rep": m.group("rep") if m else None,
            "conclusion": job.get("conclusion"),
            "queue_s": seconds(when(job.get("created_at")), when(job.get("started_at"))),
            "job_s": seconds(when(job.get("started_at")), when(job.get("completed_at"))),
            **{key: step_seconds(steps, prefix) for key, prefix in STEPS.items()},
            **phases,
            "wait": wait,
            "ready_after_start_s": readiness(phases, wait, start),
            "probe": probe,
        })
    return records


def spread(values: list) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "—"
    med = round(statistics.median(values), 2)
    return f"{med:g} ({min(values):g}–{max(values):g})" if len(values) > 1 else f"{med:g}"


def tables(records: list[dict]) -> str:
    configs: dict[str, list[dict]] = {}
    for r in records:
        configs.setdefault(r["config"], []).append(r)

    columns = [("queue s", "queue_s"), ("job s", "job_s"), ("start step s", "start_step_s"),
               ("init containers s", "init_containers_s"),
               ("pull s", "pull_s"), ("health wait s", "health_wait_s"), ("setup-php s", "setup_php_s"),
               ("composer install s", "composer_install_s"), ("wait step s", "wait_step_s"),
               ("phpunit s", "phpunit_s")]
    columns = [c for c in columns if any(r.get(c[1]) is not None for r in records)]
    out = ["| configuration | n | " + " | ".join(c[0] for c in columns) + " |",
           "| --- | --- | " + " | ".join("---" for _ in columns) + " |"]
    for name, rs in configs.items():
        ok = [r for r in rs if r["conclusion"] == "success"]
        cells = [spread([r.get(key) for r in ok]) for _, key in columns]
        out.append(f"| {name} | {len(ok)}/{len(rs)} | " + " | ".join(cells) + " |")

    if any(r["ready_after_start_s"] for r in records):
        out += ["", "| configuration | engine | ready after its container started, s | waited in the step, ms |",
                "| --- | --- | --- | --- |"]
        for name, rs in configs.items():
            for engine in sorted({e for r in rs for e in r["ready_after_start_s"]}):
                ready = [r["ready_after_start_s"].get(engine) for r in rs]
                waited = [(r["wait"] or {}).get(engine, {}).get("waited_ms") for r in rs]
                out.append(f"| {name} | {engine} | {spread(ready)} | {spread(waited)} |")

    probes = [r for r in records if r["probe"] and r["probe"]["engines"]]
    if probes:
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

    with_probe = [r for r in records if r["probe"]]
    if with_probe:
        drivers = sorted({", ".join(r["probe"]["drivers"]) for r in with_probe})
        php = sorted({r["probe"]["php"] for r in with_probe})
        out += ["", f"PHP: {', '.join(php)}. PDO drivers: {' / '.join(drivers)}."]
    errors = sorted({f"{r['config']}: {e}: {row['error']}" for r in with_probe
                     for e, row in r["probe"]["engines"].items() if "error" in row})
    failed = sorted(f"{r['job']}: {r['conclusion']}" for r in records if r["conclusion"] != "success")
    if errors or failed:
        out += ["", "Problems:", *[f"- {e}" for e in errors], *[f"- {f}" for f in failed]]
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
