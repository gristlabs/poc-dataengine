# Comprehensive Analysis: poc-dataengine

## 1. Main Purpose

A **proof-of-concept reimplementation of the Grist spreadsheet data engine** where **SQLite replaces the in-memory Python dependency graph**.

The original Grist engine (`python3/grist/engine.py`, 1542 lines) keeps all data and dependency tracking in Python memory — column objects, sorted dependency sets, recursive `_recompute` cycles. This POC asks: can SQLite serve as both data store AND recalculation engine?

Two parallel implementations exist:
- **Python** (`python3/eng/`) — the more mature one, Grist-compatible
- **Node/TypeScript** (`node/src/`) — earlier prototype, explores SQL-view-based graph queries

## 2. Key Architectural Decisions

### SQLite as the single source of truth
Everything lives in SQLite: data tables, metadata (`_grist_Tables`, `_grist_Tables_column`), dependency graphs (`cell_graph`, `filter_graph`), recalculation queue (`recalc`), and change tracking (`changes`). WAL mode, synchronous OFF, 8+ indexes on graph tables.

**Why**: Eliminates memory overhead, enables persistence across restarts, lets SQLite's query planner optimize dependency resolution.

### Two graph types — `cell_graph` and `filter_graph`
- `cell_graph(lColumn, lRow, rColumn, rRow)` — direct cell dependencies (`$A + $B`)
- `filter_graph(lColumn, lRow, rColumn, filter)` — lookup dependencies (`Users.lookupOne(Email=$Email)`)

Identity relations (same-row) use `lRow=0, rRow=0` as a sentinel — a single edge covers all rows.

### Topological sort via `seq` counter
The `recalc` table has a `seq` column. Cells with `seq=0` are ready to calculate. When done, listeners get `seq` decremented. This is a SQL-friendly topological sort replacing the original engine's recursive Python evaluation with `OrderError` exceptions.

### Lazy graph building via `OrderCellError`
When a formula reads a dirty cell (`scope.py:274`), it throws `OrderCellError`, returns `"retry"`, and the engine increments that cell's `seq`. The graph builds itself during the first calculation pass.

### Formula eval via `exec()` with Proxy objects
Formulas are compiled once, cached. `Rec.__getattr__` intercepts every field access to: register a `cell_graph` edge, check dirtiness, resolve the value from SQLite. `RecList`, `EmptyRec` handle reference/list types.

### Node version: SQL views as dependency graphs
TypeScript `GraphQueries.ts` generates `CREATE VIEW generic_graph AS ...` and `CREATE VIEW order_graph AS ...` from edge definitions. These are JOINed with `recalc` to find calculable cells. More declarative but apparently abandoned for the Python approach.

## 3. Key Files

| File | Lines | Role |
|------|-------|------|
| `python3/eng/engine.py` | 479 | **New engine core** — apply, recalculate, invalidate |
| `python3/eng/scope.py` | 368 | **Formula evaluation** — Rec proxies, dependency tracking |
| `python3/database/database.py` | 395 | **Database layer** — DocActions, schema cache |
| `python3/database/sqldatabase.py` | 289 | **SQLite foundation** — schema, PRAGMAs, graph tables |
| `python3/compare.py` | 206 | **Benchmark suite** — old vs new head-to-head |
| `node/src/Engine.ts` | 307 | **Node engine** — parallel TS implementation |
| `node/src/GraphQueries.ts` | 276 | **SQL view generation** — edges to SQL views |
| `node/src/SqlDatabase.ts` | 327 | **Node SQLite** — better-sqlite3 (synchronous) |
| `python3/grist/engine.py` | 1542 | **Original Grist engine** — copied for comparison |

Biggest data files: `sales_records.csv` (1M rows), `big.grist` (242K lines) — performance test fixtures.

## 4. Pattern Analysis

**Action protocol**: `['ActionName', 'TableId', rowId, {col: val}]` — compatible with Grist's internal format. Supports: `AddTable`, `AddColumn`, `AddRecord`, `BulkAddRecord`, `UpdateRecord`, `DeleteRecord`, `AddSummary`, `Calculate`.

**Recalculation flow**:
```
apply(action) -> changes table -> invalidate() -> recalculateBatch() loop
  each batch: seq=0 cells -> execute formula -> remove from recalc -> invalidate again
```

**Proxy-based record access**: `Rec.__getattr__` is the heart — every `$Column` access becomes a SQLite read + graph edge insertion + dirty check. This is elegant but makes every cell access a database round-trip.

**Schema-in-SQLite**: Uses integer `colRef` IDs (not string names). Negative colRef = table-level "id" pseudo-column. Extensive caching in `schema_cache`.

## 5. Protocol Analysis

**Dependency protocol — two edge types**:
- `cell_graph`: "cell L at row depends on cell R at row" (identity when both rows=0)
- `filter_graph`: "cell L depends on column R filtered by value" (for lookups)

**Recalculation protocol**:
1. Action writes to `changes` table
2. `add_to_recalc()` propagates through both graphs via SQL JOINs
3. `calculate_indegree()` sets `seq` for each new entry
4. Process `seq=0` entries, `decrease_listeners()` on completion
5. Loop until empty

**Node's graph protocol** (different): Stores edges in `graph` table with JSON-serialized relation expressions. Generates SQL views with JOINs that resolve relations. More general but harder to optimize.

## 6. Git History — Where the Work Was

**82 commits over 4 months** (Dec 2022 to Mar 2023), then dormant until 2026.

| Phase | Period | Commits | Focus |
|-------|--------|---------|-------|
| TS prototype | Dec 5-8, 2022 | 8 | Initial POC, cell listeners, lookups |
| Query optimization | Dec 13 - Jan 16, 2023 | 24 | Reimplemented queries, fast graph, cleanup |
| Python rewrite | Feb 7-24, 2023 | 25 | **Peak activity** — Python port, Grist compat |
| Integration & polish | Mar 2-16, 2023 | 14 | Vendored Grist, cell-level deps, graph simplification |
| Dormancy | 2024-2026 | 2 | gvisor testing, license update |

**Highest churn files**: `Engine.ts` (24 touches, 2021 lines churn), `SqlDatabase.ts` (24 touches, 1386 churn), `eng/engine.py` (14 touches, 997 churn). Dependency graph management was clearly the hardest problem.

**4 remote branches** besides main: `cells`, `dev`, `testing-gvisor`, `user-tables` — suggesting parallel exploration tracks.

## 7. Where This Is Going and Next Logical Steps

### The Goal
Replace Grist's in-memory engine with a SQLite-backed engine that scales better with large documents, persists dependency graphs, and enables true incremental recalculation.

### Current State
**Working**: Basic formulas, Ref columns, `lookupOne`, bulk operations, forward/backward chaining, loading real `.grist` files, benchmarking.

**Incomplete**: Summary tables (`@skip`), delete+re-add with lookups (`@skip`), Node `RemoveRecord` (TODO'd), limited function library (only `SUM`, `DATE`, `ISNUMBER`, `ISLOGICAL`), no ACL, no undo/redo, no error types, no autocomplete, no sandbox integration.

### Next Steps for Meaningful Gain

1. **Publish benchmark results** — The `compare.py` suite exists but results aren't committed. Running on realistic Grist documents and documenting where the new engine wins/loses is the decision-gate for this POC.

2. **Fix summary tables** — Skipped test at `test_summaries.py`. Summary tables are core Grist functionality. Unblocking this covers a much larger share of real documents.

3. **Sandbox integration (gvisor)** — The "Testing sqlite3 write modes under gvisor" commit shows this is already being explored. Getting the SQLite-backed engine running inside Grist's security sandbox is the path to production.

4. **Reduce per-cell SQLite round-trips** — Every `Rec.__getattr__` does a SQLite read + dirty check + graph insert. Batching these (e.g., prefetching all column values for a row, batch-inserting graph edges) could be a major performance win.

5. **Action log for undo** — Grist's undo system depends on action logging. The new engine's `apply()` needs to return the full action log the Grist server expects.

6. **Delete correctness** — The hardest graph operation. Partially working in Python, TODO in Node. Graph cleanup during deletes is critical for correctness with real documents.

## 8. Opportunities

**Batch SQL formulas**: Simple formulas like `$A + $B` could compile to `UPDATE Table1 SET C = A + B WHERE id IN (SELECT rowId FROM recalc WHERE colRef = ?)` — a single SQL statement instead of millions of Python `eval()` calls. The `cell_graph` already has enough info to detect which formulas are "SQL-safe."

**Incremental graph trust**: Currently, dependencies are re-discovered every time a formula runs (calling `listen()` and `is_dirty` per access). The persistent `cell_graph` could be treated as a cache — trust it on subsequent evaluations, skip re-registering known edges. This eliminates the per-cell overhead for steady-state operation.

**Prepared statement caching in Python**: The TypeScript engine caches prepared statements (`SqlDatabase.ts:94-104`). The Python engine does not — every `db.query()` compiles a new statement. The hot paths (`is_dirty`, `resolve`, `listen`) execute the same SQL template millions of times with different parameters.

**WAL-mode read concurrency**: WAL mode is already enabled. This could allow serving read queries (fetching table data for display) while computation is ongoing — something the in-memory engine can't do since it mutates shared data structures.

**Parallel column computation**: SQLite supports concurrent reads. Multiple formula columns with no inter-dependencies could be computed in parallel threads. The `recalc` table's in-degree counting already identifies independent cells (all those with `seq=0`).

**Consolidate on TypeScript**: The TypeScript implementation is architecturally cleaner (the `Queries.ts` pipe system, the `Expression` type algebra in `GraphQueries.ts`). If the goal is to eliminate the Python sandbox, investing in the TypeScript path would reduce maintenance burden. `better-sqlite3` provides synchronous access matching the computation model, and the Node.js engine is where the Grist server already runs.

## 9. Key Risks

**Per-cell SQLite overhead**: Every cell evaluation requires: 1 `is_dirty` SQL query, 1 `resolve` SQL query, 1+ `listen` SQL inserts. For a formula accessing 5 columns, that's 15+ SQLite operations per cell. At 100k cells = millions of SQLite ops. This is the fundamental tension of the architecture.

**In-degree counting cost**: `calculate_indegree` runs a 3-way UNION query for every newly-dirty cell. `increment_listeners`/`decrease_listeners` run similar queries after every cell computation. Worst case is O(cells * edges).

**Circular dependency detection is weak**: Only `recalc_length() > 0` check at end of recalculation. No explicit cycle detection like the original engine's `_locked_cells`.

**TypeScript/Python divergence**: The two implementations have already diverged. TypeScript uses string-based `[tableId, colId, rowId]` cells; Python uses integer `colRef` values. TypeScript graph uses expression trees; Python uses flat integer tuples. Maintaining both doubles the effort.

**Formula compatibility**: `functions.py` has only 5 functions. Real Grist documents use dozens (`VLOOKUP`, `AVERAGE`, `CONCATENATE`, `DATEADD`, `CONTAINS`, etc.). Each must be reimplemented with exact behavioral compatibility.

## 10. Incomplete Features Blocking Real-World Usage

Three specific gaps that would cover the majority of real Grist documents:

1. **RefList columns** (`test_ref_list.py` — skipped): `RecList.__getattr__` creates individual `Rec` objects per item with no bulk dependency mechanism.
2. **lookupRecords invalidation** (`test_lookup_list.py` — skipped): `lookupRecords` has commented-out `add_edge` calls; `monitor()` is only used by `lookupOne`.
3. **Summary tables** (`test_summaries.py` — skipped): Code exists but test is skipped.
