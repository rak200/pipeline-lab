# pipeline-lab

A temporary repository for rak200/workflow's
[RFC 0001 — Databases in the shared pipeline](https://github.com/rak200/workflow/blob/master/docs/proposals/0001-databases-in-the-pipeline.md).
It measures what a database job would cost in the shared PHP pipeline, runs the proposal's canaries,
and tries what its options do not list. The numbers go back to the proposal's *What it costs*.

It sits **outside the baseline on purpose**. It is not onboarded, so it carries no seeded files and
no ruleset, and any workflow can run here, including a modified copy of rak200/.github's `php.yml`.
Nothing here is a contract, and nothing depends on it.

When the study ends, the repository is archived, not deleted, as rak200/workflow's `REPOSITORY.md` §2
asks.

## Measurements

From the proposal's *What it costs* and *The lab*:

| # | Measurement | Status |
| --- | --- | --- |
| 1 | Start-up per engine, from the image pull to a passing health check | measured: [e1](results/e1-startup.md), [e2](results/e2-readiness.md) |
| 2 | Whether `setup-php` with `mbstring, bcmath` already has `pdo_mysql` and `pdo_pgsql` | answered, yes: [e1](results/e1-startup.md) |
| 3 | Services inside the matrix against one database job beside it, and the effect on `gate` | measured: [e3](results/e3-database-job.md), [e4](results/e4-docker-run.md) |
| 4 | The canaries: a failing database case, missing services, the variant switched off | planned |
| 5 | Data on `tmpfs` with durability off, and the smaller images | planned |
| 6 | `mutation` with the database cases | planned |
| 7 | Spurious failures over repeated runs | planned |
| 8 | Alternatives: a `container:` job, `docker compose` in a step, an image with its configuration baked in, floor and current engine versions | `docker run` in a step measured: [e4](results/e4-docker-run.md); the rest planned |
| 9 | A public runner against a private one | needs a private run |

`e1b-empty-image` answers a design question rather than a cost: whether a service whose image is
an empty string is skipped, which would let one job switch its databases on with an input. **It is**
([run 46857397534](https://github.com/rak200/pipeline-lab/actions/runs/46857397534)): the job with an
empty image has no `Initialize containers` step and no container, and the job beside it runs
`postgres:17-alpine`.

## Running one

Every workflow here is `workflow_dispatch` only. Run it, then read its timings back:

```sh
gh workflow run e1-startup.yml -R rak200/pipeline-lab
python3 scripts/collect.py <run-id>
```

`collect.py` writes the raw records to `results/<run-id>.json` and prints the tables, aggregated
per configuration as median (min–max). Its timings come from the API: each job's queue and duration,
each step's duration, and the phases of `Initialize containers` read off the job log.
