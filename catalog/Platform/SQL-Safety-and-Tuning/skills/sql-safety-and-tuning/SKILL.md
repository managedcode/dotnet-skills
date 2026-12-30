---
name: sql-safety-and-tuning
description: Use when writing, reviewing, or running SQL that changes data (UPDATE, DELETE, MERGE, backfill) or when tuning a slow query. Not for schema migrations — use database-migrations.
---

# SQL Safety and Tuning

> Author: Gustavo Lima ([@gustavolima007](https://github.com/gustavolima007)). Canonical source: https://github.com/gustavolima007/sql-safety-and-tuning · MIT license, keep this attribution.

Most production database incidents are not exotic. They are an `UPDATE` without a
`WHERE`, a `DELETE` that matched more rows than expected, or a "tuning" change
that made the query faster by quietly returning different rows. This skill is the
discipline that prevents all three.

## When to use

- Writing or reviewing `UPDATE`, `DELETE`, `MERGE`, or a data backfill.
- Running a one-off fix script against production data.
- Tuning a slow query: adding an index, rewriting a join, changing statistics.
- Reviewing a PR that contains hand-written SQL.

## When NOT to use

- Schema changes and online DDL — [`database-migrations`](../database-migrations).
- Application performance work outside the database — [`performance-optimization`](../performance-optimization).

## Rule 1: No write without a proven row count

Before any `UPDATE`/`DELETE`/`MERGE` runs, prove how many rows it touches:

```sql
-- 1. Count first, with the exact same predicate.
SELECT COUNT(*) FROM orders
 WHERE status = 'pending' AND created_at < DATE '2026-01-01';

-- 2. Eyeball a sample of the actual rows.
SELECT id, status, created_at FROM orders
 WHERE status = 'pending' AND created_at < DATE '2026-01-01'
 LIMIT 20;
```

- **No `WHERE`, no run.** A write with no predicate is a full-table change; it
  needs explicit confirmation that the whole table is intended, in writing.
- **Predicate must be selective and literal.** `WHERE 1=1`, `WHERE id > 0`, or a
  variable that can be NULL are not predicates — they are accidents waiting for
  a parameter.
- **Expected vs. actual.** State the expected row count before running. If the
  statement reports a different number, roll back and investigate — do not
  commit and hope.
- **Wrap in a transaction** when the engine allows it, verify, then commit.
  Autocommit is how a typo becomes permanent.
- **Batch large writes.** 1k–10k rows per batch with a throttle; one giant
  statement holds locks, bloats undo/WAL, and cannot be stopped halfway.
- **Idempotent or resumable.** Running the script twice must not double-apply
  the change. Guard with the state you are changing (`AND status = 'pending'`).

## Rule 2: Tuning must not change the result

A faster query that returns different rows is not tuned — it is wrong.

- **Capture the baseline first:** row count, a checksum or aggregate of key
  columns, and the execution plan, before changing anything.
- **Compare after:** same row count, same aggregates, no duplicates introduced
  or removed. Joins are the usual suspect: a new join path can fan out rows
  (duplicates) or silently drop them (inner vs. outer join, NULL handling).
- **Watch NULL semantics.** `NOT IN` with a NULL in the subquery returns no
  rows; rewriting it as `NOT EXISTS` changes the result. `<>` excludes NULLs.
  These are correctness changes disguised as tuning.
- **Statistics before indexes.** Stale statistics cause bad plans; refresh them
  before adding an index to fix a plan the optimizer chose blind.
- **One change at a time.** Index + rewrite + hint together means you cannot
  tell which one helped — or which one broke the result.
- **Measure on production-like data.** A plan that is fast on 10k dev rows can
  be catastrophic on 50M production rows, and vice versa.
- **Record before and after, always.** Whenever this skill is triggered for
  tuning, write down the starting state (query time, plan, rows read) and,
  after the change, the final state measured the same way. Report the gain in
  plain numbers: "2min → 30s, 75% faster, same result". No recorded baseline,
  no claimed improvement.

## Rule 3: Every filter, join and sort column needs an index check

When code filters, joins or orders by a column — WHERE, JOIN ON, ORDER BY,
GROUP BY — check whether an index covers it. Filtering or sorting products by
name without an index on that column means a full scan on every screen load.

- **No index, say so.** If the filter/join/sort column has no usable index,
  tell the user plainly which column is exposed and what it costs (full scan,
  sort in memory).
- **Suggest the exact index.** Propose the concrete CREATE INDEX (columns in
  the right order: equality filters first, then range/sort), not a vague
  "consider indexing".
- **User decides.** Creating an index is a production change: present the
  suggestion and wait for an explicit OK. On a no, record the decision and
  move on — never create it silently.
- **Check selectivity first.** A low-cardinality column (status with 3 values)
  may not deserve a standalone index; suggest a composite with the real
  filter instead, and say why.

## Rule 4: Respect locks and the people behind them

- Set a lock timeout on maintenance statements; fail fast instead of queueing
  behind — and blocking — application traffic.
- Long transactions hold row locks and block writers. Keep them short; never
  hold one open across a human decision.
- Check for blocking sessions before and after a big write. If your script is
  the blocker, that is an incident, not a batch job.

## Anti-patterns

| Anti-pattern | Why it hurts |
|--------------|--------------|
| `UPDATE`/`DELETE` with no `WHERE` | Full-table change from one missing line |
| Running the fix before the `SELECT COUNT(*)` | No expected number means no way to notice a mistake |
| Tuning by rewriting joins without comparing row counts | Duplicated or dropped rows ship silently |
| Adding an index to fix a plan built on stale statistics | Treats the symptom, adds write overhead forever |
| One 10M-row statement in autocommit | Locks, undo/WAL bloat, no rollback point |
| `NOT IN` over a nullable column | Returns zero rows the day a NULL appears |

## Interaction with other skills

- [`database-migrations`](../database-migrations) — schema change safety; this skill covers data writes and query tuning.
- [`performance-optimization`](../performance-optimization) — measuring before tuning, beyond the database layer.
- [`deploy-safety`](../deploy-safety) — shipping the code change that carries the SQL.

## Verification checklist

- [ ] Row count proven with the exact predicate before the write
- [ ] Sample rows eyeballed; expected count stated before running
- [ ] Transaction or batching in place; rollback path known
- [ ] Script is idempotent or resumable
- [ ] Tuning change compared: same rows, same aggregates, plan captured before/after
- [ ] Statistics checked before adding any index
- [ ] Lock timeout set; blocking sessions checked after
- [ ] Every WHERE/JOIN/ORDER BY column checked for an index; missing ones suggested with exact CREATE INDEX and user OK/negative recorded
