# e2-readiness — the readiness wait moved into a step

Run [46987226599](https://github.com/rak200/pipeline-lab/actions/runs/46987226599), 2026-12-02: four
configurations, five jobs each, all twenty green. Raw records: [`46987226599.json`](46987226599.json).
Values are the median, with the range across the five jobs.

The `-health` configurations declare a 1 s health check, as `e1-startup` did, so the runner waits
before the first step. The `-step` ones declare none: the runner does not wait, the engines start while
the job checks out and sets up PHP, and [`probe/wait.php`](../probe/wait.php) polls each engine every
100 ms in a step.

## Jobs

| configuration | job s | init containers s | health wait s | wait step s |
| --- | --- | --- | --- | --- |
| mariadb-health | 24 (17–28) | 13 (10–13) | 6.6 (6.2–6.9) | 0 (0–1) |
| mariadb-step | 15 (12–18) | 5 (4–6) | 0.3 (0.2–0.4) | 1 (0–4) |
| both-health | 24 (17–25) | 13 (10–15) | 2.3 (2.3–5.9) | 1 (0–1) |
| both-step | 21 (20–24) | 12 (7–14) | 0.2 (0.2–0.3) | 0 (0–0) |

## What it shows

- **MariaDB is ready about 5 s after its container starts**: 4.9 s (4.4–7.9) in `mariadb-step`, the one
  configuration where the step began before the engine answered. It waited 0.3 s there; the rest was
  hidden behind checkout and `setup-php`. PostgreSQL answered at the runner's 2 s check in every job
  of `e1-startup`.
- **The runner's backoff turns 5 s into 6 or 14.** Here MariaDB was found at the 6 s check
  (`mariadb-health`, 6.6 s); in `e1-startup` it was usually found at 14 s. The engine varies by a few
  seconds, and the backoff turns that into a jump of eight.
- **With one service, the step saves 9 s a job** (24 s to 15 s).
- **With two, it saves 3 s** (24 s to 21 s), because the wait was never the bulk. The runner starts
  services one after the other, pull and start each, before the first step: 12 s for two services
  even with no health check. MariaDB, started first, is ready by the time PostgreSQL is up.
- **The readiness column of the `-health` and `both-step` jobs is not the engine's.** There the step
  ran after the engine was already up (it waited 1 to 25 ms), so the number only says when the step
  ran. The raw records keep it; the table above leaves it out.

## What it changes

What remains before the first step, with two services, is the runner pulling and starting them one by
one. A step that starts the containers itself (`docker run -d`) would let the pulls run during setup
and install as well. That is measurement 8's `docker run` alternative, and the next one worth running.
