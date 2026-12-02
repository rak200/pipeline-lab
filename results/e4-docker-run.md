# e4-docker-run — what databases add to a job that already exists

Run [46989246724](https://github.com/rak200/pipeline-lab/actions/runs/46989246724), 2026-12-02: one
job warming Composer's cache, then three versions of the same job, five each, all green. Raw records:
[`46989246724.json`](46989246724.json). Values are the median, with the range across the five jobs.

The job is e3's: it checks out rak200/sql-builder at 0.14.1, sets up PHP 8.4, restores Composer's
cache, installs, and runs the database suite. The three versions differ only in the databases:

- **baseline:** none, and the database cases skip.
- **db-docker-run:** the first step starts both engines with `docker run -d` in the background and
  returns at once, so the pulls and the initialisation run during checkout, `setup-php` and
  `composer install`. A step waits for them before the suite.
- **db-services-step:** services without a health check, as e3's `db-step`.

## Jobs

| configuration | job s | added by the databases | before the first step s | setup-php s | composer install s | wait step s |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 (19–25) | — | — | 3 (3–3) | 9 (9–10) | — |
| db-docker-run | 28 (25–32) | 8 s | — (the start step takes 0 s) | 4 (3–5) | 9 (8–10) | 0 (0–1) |
| db-services-step | 35 (29–46) | 15 s | 11 (7–13) | 3 (2–4) | 9 (8–10) | 0 (0–1) |

## What it shows

- **Starting the engines from a step halves what they add to a job**: 8 s against 15 s for services.
- **What remains is contention, not waiting.** The start step returns at once, and the wait step finds
  both engines up (0 to 1 s). But the pulls and the initialisation share the runner with the steps
  that follow, and each of those runs a little slower: both checkouts, `setup-php` and the cache
  restore take about a second more each. Those seconds add up to the 8.
- **Services cost their start-up before the first step**, 11 s here, and nothing overlaps it.

## What it changes

For open question 7 of the proposal, the three ways of placing the databases now have a number each:

| Placement | Added to the gate's path | Added runner time per run |
| --- | --- | --- |
| A job beside the matrix (e3) | nothing, at 37 s against 88 s | about 37 s, a whole minute on a private repository |
| Inside the `PHP 8.4` job, started by a step | about 8 s | about 8 s, often no extra billed minute |
| Inside the `PHP 8.4` job, as services | about 15 s | about 15 s |

The second and third rows are this experiment's differences, carried over to a job they were not run
in. The `PHP 8.4` job's own steps differ, so they are estimates, not measurements of it.
