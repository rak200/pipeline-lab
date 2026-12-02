# e3-database-job — a whole database job, against the gate's path

Run [46987235034](https://github.com/rak200/pipeline-lab/actions/runs/46987235034), 2026-12-02: one job
warming Composer's cache, then two service styles, five jobs each, all green. Raw records:
[`46987235034.json`](46987235034.json). Values are the median, with the range across the five jobs.

Each database job does what a variant's would: it checks out rak200/sql-builder at 0.14.1, sets up
PHP 8.4, restores Composer's cache as `php.yml` does, runs `composer install`, copies in a database
suite ([`lab-tests/`](../lab-tests/LabDatabaseRoundTripTest.php), 40 prepared round trips through
sql-builder, 20 per engine) and runs it with `phpunit --group database`.

## Jobs

| configuration | job s | init containers s | health wait s | setup-php s | composer install s | wait step s | phpunit s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| warm-cache | 78 | — | — | 2 | 66 | — | — |
| db-health | 37 (35–44) | 14 (12–23) | 6.1 (2.3–15.0) | 3 (2–3) | 10 (8–10) | 0 (0–0) | 0 (0–1) |
| db-step | 37 (31–39) | 12 (8–14) | 0.3 (0.2–0.3) | 3 (3–4) | 10 (9–11) | 1 (0–1) | 0 (0–1) |

## What it shows

- **A whole database job takes 37 s**, in either style. sql-builder's own `PHP 8.4` job, the path its
  gate waits on, took a median of 88 s over its last twelve green runs. **A database job beside the
  matrix finishes well inside it, so it adds nothing to the gate's latency.**
- **Where the 37 s go:** 12 to 14 s of container start before the first step, 10 s of
  `composer install` from a warm cache, 3 s of `setup-php`, under a second of suite, and checkouts and
  bookkeeping for the rest.
- **The cache is worth 56 s.** `composer install` took 66 s cold and 10 s warm, the same 10 s
  sql-builder's `PHP 8.4` job pays. A database job must share the matrix's cache key, or it pays the
  cold install on every run.
- **The service style barely matters here.** With two services the runner's sequential pull and
  start dominates, and both engines are long ready by the time `composer install` ends: the wait step
  took under a second, and the readiness column of the collector is only the moment it ran.
- **The suite is not the cost.** 40 round trips with PHPUnit's start-up take under a second.

## What it changes

- **Services inside the matrix would put the 12 to 14 s on the gate's path**, since the runner starts
  services before the first step. A job beside it does not. The other price of a separate job is
  minutes: about 37 s a run, free on a public repository, and rounded up to a whole minute on a
  private one.
- **A step that starts the containers itself** would let them start during `composer install`, which
  is long enough to hide both engines. That would make services inside the matrix almost free on the
  gate's path, and is the next measurement.
