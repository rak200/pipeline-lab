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

## Planned measurements

From the proposal's *What it costs* and *The lab*:

| # | Measurement | Status |
| --- | --- | --- |
| 1 | Start-up per engine, from the image pull to a passing health check | planned |
| 2 | Whether `setup-php` with `mbstring, bcmath` already has `pdo_mysql` and `pdo_pgsql` | planned |
| 3 | Services inside the matrix against one database job beside it, and the effect on `gate` | planned |
| 4 | The canaries: a failing database case, missing services, the variant switched off | planned |
| 5 | Data on `tmpfs` with durability off, and the smaller images | planned |
| 6 | `mutation` with the database cases | planned |
| 7 | Spurious failures over repeated runs | planned |
| 8 | Alternatives: a `container:` job, `docker compose` in a step, an image with its configuration baked in, floor and current engine versions | planned |
| 9 | A public runner against a private one | needs a private run |
