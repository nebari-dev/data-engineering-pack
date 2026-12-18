# Data contract

![Contract and validator boundary](figure-5-contract.svg)

Data Contract CLI runs the quality rules in [contracts/orders.yaml](../contracts/orders.yaml). The gate verifies the contract structure, binds the delivery ID used by SQL rules, and records a decision from the report.

## Contract file

![Contract file elements and their effect](figure-6-contract-file.svg)

Markers **1–6** affect execution and are included in the contract fingerprint; marker **7** is documentation only and can be edited without invalidating existing deliveries.

## Rules

| Rule ID | Checks | Passes when |
|---|---|---|
| `nonempty` | Delivery contains orders | Order count `> 0` |
| `order-charge-match` | Every order's declared total equals the sum of its line amounts | Inconsistent count `= 0` |

Reconciliation formula (cent truncations follow [TPC-H 3.0.1 §3.3.2.1](https://www.tpc.org/tpc_documents_current_versions/pdf/tpc-h_v3.0.1.pdf); orders without lines fail):

```text
line amount = trunc(trunc(extended_price × (1 − discount), 2) × (1 + tax), 2)
order total = sum of its line amounts
```

## Held diagnostics

When `order-charge-match` fails, the gate saves structured diagnostics in `delivery.evidence` alongside the full validation report: failed rule IDs, checked/failed order counts, failure rate, and up to 10 failing order examples (declared total, calculated total, discrepancy, and missing-lines flag). If diagnostics fail to run, `evidence_available` is set to `false` without altering the `held` decision.

## Authoring and changing rules

Every SQL rule must use `type: sql`, scope rows with `'${DELIVERY_ID}'::uuid`, and qualify tables as `"${schema}".table`. Rule authors must verify that the predicate excludes other deliveries. Before deploying a rule change, run `make contract-check` locally, update your GitSync revision, and trigger a new DAG run.

## Fingerprints

![Digests and questions they answer](figure-7-fingerprints.svg)

| Change | Effect on next run |
|---|---|
| Rule name or description | None — existing deliveries and replays stay valid |
| Rule SQL, threshold, new rule, gate SQL function, or `datacontract-cli` version | Execution digest changes — stages and validates a new delivery; old replays are refused |
| Application code | Execution digest unchanged — decided deliveries keep status; `pending` deliveries run the new code |
| Month's source rows | Input digest changes — stages a new delivery |
| Nothing | Reuses latest delivery without copying; outcome follows its [status](how-it-works.md#statuses) |

## What the contract does not solve

| Risk | Current protection | Remaining limit |
|---|---|---|
| Diagnostics drifting from rule | Reuses contract SQL CTEs | Checks SQL shape only, not business meaning or row grain |
| Obsolete validation reuse | Execution digest | Detects covered changes, not semantic correctness |
| Wrong business formula | Code review + scenario tests | A consistent but incorrect formula still passes |
| Missing or stale data | `nonempty`, `order-charge-match` | Missing individual orders, stale sources, and offsetting line errors go undetected |
