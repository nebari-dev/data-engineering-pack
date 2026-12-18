# How it works

## Core idea

![Source, deliveries, contract check and readers](figure-3-data-path.svg)

Readers never query raw source tables directly. Each run creates or reuses a **delivery**—a sealed copy of one reporting month—and a per-month **publication pointer** selects which delivery is live. Downstream consumers query two views (`accepted_order` and `accepted_lineitem`) joined to that pointer.

## Three phases

![One request, three phases, one delivery](figure-4-monthly-run.svg)

Each run targets one `reporting_month` and binds to a single delivery across three sequential phases:

1. **Prepare (`prepare_delivery`)** — Computes an **input digest** (hash of the month's source rows in a single consistent snapshot) and an **execution digest** (hash of the executable contract, validator version, and schema). If the month's latest delivery already matches both, it reuses that delivery without copying rows; otherwise it stages a new delivery and binds the run to it. Retrying the same run always returns its bound delivery (or refuses if the executable contract changed).
2. **Validate (`validate_delivery`)** — If the delivery is still `pending`, runs the contract rules against it and records a decision as the `validator` role: `validated` (all rules passed), `held` (a rule failed; diagnostic examples are saved), or `pending` (incomplete or errored report). Already-decided deliveries return their stored decision without rerunning.
3. **Publish (`publish_delivery`)** — Runs only after validation passes. Atomically moves the month's publication pointer and marks the delivery `published` if it is newer than the current publication (higher `observation_sequence`), or marks it `stale` if a newer delivery is already live. Because registration order—not source timestamps—governs publication, a newer `held` delivery never blocks an older valid one.

## Statuses

| Status | Visible to readers | Next task behavior | Exit code |
|---|---|---|---|
| `pending` | No | `validate` runs rules and records a decision | `1` |
| `validated` | No | `publish` moves pointer or marks `stale` | `0` |
| `held` | No | `validate` returns stored decision (no rerun) | `3` |
| `published` | While pointer names it | No-op | `0` |
| `stale` | No | No-op | `0` |

Exit codes apply to validation and publication (`prepare_delivery` succeeds whenever it binds a delivery, even a `held` one). `held`, `published`, and `stale` are final states; a replaced delivery keeps status `published` while the pointer moves on.

## Source data

![Source tables read by the gate](figure-2-source.svg)

A reporting month selects customer `orders` by `order_date` and all matching `lineitem` rows. Database constraints check keys and ranges, while the [data contract](data-contract.md#rules) verifies that every order's declared total equals the sum of its lines.

## PostgreSQL lock

Each phase holds a schema-level PostgreSQL advisory lock so `prepare_delivery` assigns `observation_sequence` in the exact order source snapshots are read, even if multiple orchestrators or external callers run concurrently. Gate tasks release the lock at phase end; direct SQL ignores it, though the publication transaction protects the pointer on its own.

## Lineage

With OpenLineage HTTP enabled, phases emit `START` and `COMPLETE`/`FAIL` events to Marquez (`prepare` reports source/staged datasets only when it actually reads or copies; `publish` reports accepted views only when the pointer moves). Lineage errors are logged and ignored so publication never depends on Marquez.
