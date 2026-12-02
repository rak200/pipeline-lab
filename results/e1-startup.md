# e1-startup — engine start-up and PDO drivers

Run [46857388359](https://github.com/rak200/pipeline-lab/actions/runs/46857388359), 2026-12-02: six
configurations, five jobs each, all thirty green. The steps copy `php.yml@2.20.1`'s matrix job (same
action pins, same `setup-php` inputs). Raw records: [`46857388359.json`](46857388359.json). Values are
the median, with the range across the five jobs.

## Jobs

| configuration | job s | init containers s | pull s | health wait s | setup-php s |
| --- | --- | --- | --- | --- | --- |
| none | 9 (7–13) | — | — | — | 3 (3–4) |
| postgres-alpine | 15 (14–18) | 7 (6–9) | 3.0 (2.6–3.4) | 2.3 (2.3–2.4) | 3 (2–4) |
| postgres-debian | 17 (15–20) | 8 (8–11) | 4.3 (3.9–4.8) | 2.3 (2.3–2.5) | 3 (2–4) |
| mariadb | 29 (22–31) | 19 (14–22) | 3.3 (2.8–4.1) | 14.4 (6.6–14.8) | 3 (3–4) |
| both-1s | 23 (22–26) | 14 (11–18) | 3.4 (2.7–3.7) | 2.2 (2.2–6.1) | 3 (3–4) |
| both-5s | 34 (33–43) | 23 (17–29) | 2.9 (2.7–4.3) | 14.3 (8.0–15.0) | 4 (3–4) |

Jobs waited a median of 2 s for a runner in every configuration, with thirty dispatched at once.

## The runner's wait is the cost, not the engine

- **The runner polls with a fixed backoff.** Before the first step it waits for every service that
  declares a health check, and the job log's `Waiting for all services to be ready` group shows how:
  it inspects at once, then after 2, 4 and 8 s, so the checks land about 0, 2, 6 and 14 s after the
  start.
- **PostgreSQL is healthy at the 2 s check** in every run.
- **MariaDB misses it, and usually the 6 s one too.** Its entrypoint starts a temporary server to
  create the database and user, shuts it down and starts again: in one job's server log, 10:04:28 and
  10:04:30. It was still `starting` at the 6 s check and found `healthy` at 14 s. The engine was
  ready somewhere in between; the backoff decides what the job pays.
- **The compose stack's health settings cost about 11 s a job.** Its 5 s interval and start periods
  (`both-5s`) take 34 s where a 1 s interval (`both-1s`) takes 23 s.
- **Pulls are not the problem:** 3 to 4 s for images of 107 to 167 MB. The Debian PostgreSQL image
  costs about 1.3 s more than Alpine.
- **Two services overlap.** `both-1s` (14 s of initialisation) costs less than `mariadb` alone
  (19 s): the runner starts MariaDB first, and by the time PostgreSQL is up and the checks begin,
  MariaDB has had a head start on the backoff.

## Drivers

PHP 8.4.28, as `setup-php` installs it with `extensions: mbstring, bcmath`, carries the PDO drivers
`dblib, firebird, mysql, odbc, pgsql, sqlite, sqlsrv`. **A database job needs no change to the
extensions literal**, which closes the one case `REPOSITORY.md` §1.3 left open for this variant.

## Round trips

For orientation only: the runners are shared, and the spread is wide.

| configuration | engine | connect ms | `SELECT ?` µs | 500 inserts, one transaction, ms | 100 inserts, autocommit, ms |
| --- | --- | --- | --- | --- | --- |
| mariadb | mariadb | 1.2 (1.0–1.8) | 74 (68–167) | 44 (36–84) | 23 (20–40) |
| both-1s | mariadb | 1.2 (0.9–1.5) | 54 (23–117) | 32 (17–68) | 30 (11–37) |
| postgres-alpine | pgsql | 12.3 (10.1–16.0) | 115 (90–143) | 69 (50–80) | 26 (25–30) |
| postgres-debian | pgsql | 12.1 (8.6–17.7) | 116 (53–126) | 65 (30–69) | 24 (16–24) |
| both-1s | pgsql | 8.6 (6.6–12.9) | 53 (48–141) | 31 (23–71) | 23 (7–32) |

An autocommit insert costs about 0.25 ms on either engine, so a durable commit is cheap on these
runners. Data on `tmpfs` with durability off has little to win at this scale; measurement 5 confirms
or retires that.

## What it changes

- **The health check is where the time goes.** Dropping it from the service and waiting in a step
  instead skips the runner's backoff, and lets the engines start while PHP is set up. That is the
  next measurement.
- **The database job's size is now bounded.** Both engines add 14 s to a job at best and 25 s with
  the compose stack's settings. Whether such a job, with `composer install` and a suite, finishes
  before sql-builder's `PHP 8.4` path (88 s) is measurement 3.
