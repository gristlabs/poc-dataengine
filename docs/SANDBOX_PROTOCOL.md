# Grist Data Engine Sandbox Protocol

Extracted from instrumented grist-core running 24 nbrowser tests (Smoke, Formulas, ReferenceColumns).
250 sandbox calls captured across 9 distinct functions.

---

## Communication Layer

The Grist server (Node.js) communicates with the Python data engine via **marshal-serialized messages on pipes** (stdin/stdout in minimal mode, or fds 3/4 in classic mode). All calls are **request/response**: the server calls `pyCall(funcName, ...args)` and awaits a return value.

Message codes:
- `CALL = null` — function call
- `DATA = true` — return value
- `EXC = false` — exception

---

## Lifecycle: Call Sequence

A typical document lifecycle observed from the logs:

### 1. Schema Migration (if needed)
```
create_migrations(all_tables, metadata_only=true)  → DocAction[]
create_migrations(all_tables, metadata_only=false) → DocAction[]
```

### 2. Load Document
```
load_meta_tables(tables_data, columns_data) → table_names[]
load_table(table_name, table_data)          → null   (called N times, once per table)
```

### 3. Initialize
```
get_table_stats()                           → stats dict
initialize(doc_url)                         → null
```

### 4. Initial Calculation
```
apply_user_actions([["Calculate"]], user)   → ActionGroup
```

### 5. User Interactions (repeated)
```
apply_user_actions(actions, user)           → ActionGroup
fetch_table(table_id, formulas, query)      → TableData
autocomplete(txt, table_id, col_id, row_id, user) → suggestions[]
```

### 6. New Empty Document (alternative to step 2)
```
load_meta_tables({empty}, {empty})          → table_names[]
load_table(meta_table_name, {empty})        → null  (for each meta table)
initialize(doc_url)                         → null
apply_user_actions([["Calculate"]], user)   → null-ish ActionGroup
apply_user_actions([["AddEmptyTable"]], user) → ActionGroup
```

---

## Function Signatures

### `load_meta_tables(tables_data, columns_data) → string[]`

Loads the `_grist_Tables` and `_grist_Tables_column` metadata.

**Args:**
- `tables_data`: dict with parallel arrays (marshal-decoded from Buffer):
  ```json
  {
    "id": [1, 2, 3],
    "tableId": ["Films", "Performances", "Friends"],
    "primaryViewId": [1, 3, 5],
    "summarySourceTable": [0, 0, 0],
    "onDemand": [0, 0, 0],
    "rawViewSectionRef": [14, 16, 15],
    "recordCardViewSectionRef": [17, 19, 18]
  }
  ```
- `columns_data`: dict with parallel arrays:
  ```json
  {
    "id": [1, 2, 3, ...],
    "parentId": [1, 1, 1, ...],
    "parentPos": [0, 1, 2, ...],
    "colId": ["manualSort", "Title", "Budget", ...],
    "type": ["ManualSortPos", "Text", "Numeric", ...],
    "widgetOptions": ["", "", "", ...],
    "isFormula": [false, false, false, ...],
    "formula": ["", "", "", ...],
    "label": ["manualSort", "Title", "Budget", ...],
    "description": ["", "", "", ...],
    "untieColIdFromLabel": [false, false, false, ...],
    "summarySourceCol": [0, 0, 0, ...],
    "displayCol": [0, 0, 0, ...],
    "visibleCol": [0, 0, 0, ...],
    "rules": [null, null, null, ...],
    "reverseCol": [0, 0, 0, ...],
    "recalcWhen": [0, 0, 0, ...],
    "recalcDeps": [null, null, null, ...]
  }
  ```

**Returns:** List of table names to load (user tables + remaining meta tables):
```json
["Films", "Friends", "Performances", "_grist_ACLMemberships", "_grist_ACLPrincipals", ...]
```

---

### `load_table(table_name, table_data) → null`

Loads one table's data into the engine.

**Args:**
- `table_name`: string (e.g. `"Films"`, `"_grist_ACLRules"`)
- `table_data`: dict with parallel arrays (marshal-decoded):
  ```json
  {
    "id": [1, 2, 3],
    "Title": ["Toy Story", "Forrest Gump", "Jurassic Park"],
    "Budget": [30, 55, 63]
  }
  ```
  Empty tables: `{"id": [], "col1": [], "col2": []}`

**Returns:** `null`

---

### `initialize(doc_url) → null`

Sets up document context (seeds randomness, stores URL).

**Args:**
- `doc_url`: string (e.g. `"http://localhost:8295/o/docs/doc/abc123"`)

**Returns:** `null`

---

### `get_table_stats() → dict`

Returns row counts and byte sizes for all tables.

**Args:** none

**Returns:**
```json
{
  "num_user_tables": 3,
  "_grist_Tables_rows": 3,
  "_grist_Tables_bytes": 290,
  "_grist_Tables_column_rows": 14,
  "_grist_Tables_column_bytes": 2146,
  ...
}
```

---

### `apply_user_actions(actions, user) → ActionGroup`

The core function. Applies user actions and returns results.

**Args:**
- `actions`: list of action tuples:
  ```json
  [
    ["AddRecord", "Table1", null, {"A": "hello"}],
    ["UpdateRecord", "Table1", 1, {"A": "world"}]
  ]
  ```
- `user`: dict (nullable):
  ```json
  {
    "Name": "Chimpy",
    "UserID": 10,
    "Access": "owners",
    "Origin": null,
    "LinkKey": {},
    "Email": "user@example.com",
    "SessionID": "u10",
    "UserRef": "abc123",
    "ShareRef": null,
    "Type": null,
    "IsLoggedIn": true
  }
  ```

**Returns:** ActionGroup dict:
```json
{
  "rowCount": {"1": 6, "2": 13, "total": 25},
  "envelopes": [{"recipients": ["#ALL"]}],
  "stored": [
    [0, ["AddRecord", "Table1", 1, {"A": "hello"}]],
    [0, ["BulkUpdateRecord", "Table1", [1,2,3], {"formula_col": [10,20,30]}]]
  ],
  "direct": [
    [0, true],
    [0, false]
  ],
  "calc": [],
  "undo": [
    [0, ["RemoveRecord", "Table1", 1]],
    [0, ["BulkUpdateRecord", "Table1", [1,2,3], {"formula_col": [null,null,null]}]]
  ],
  "retValues": [1],
  "rules": []
}
```

**ActionGroup fields:**
- `rowCount`: `{tableRef: count, "total": totalCount}` — row counts per table
- `envelopes`: ACL envelopes, usually `[{"recipients": ["#ALL"]}]`
- `stored`: `[envelope_index, DocAction][]` — actions to persist
- `direct`: `[envelope_index, bool][]` — true if action was directly from user (not computed)
- `calc`: `[envelope_index, DocAction][]` — calculated formula changes
- `undo`: `[envelope_index, DocAction][]` — reverse actions for undo
- `retValues`: one return value per input action (e.g. new row ID for AddRecord)
- `rules`: access rule changes (usually empty)

**User Action Types Observed (16 types):**

| Action | Format | Frequency |
|--------|--------|-----------|
| `UpdateRecord` | `["UpdateRecord", tableId, rowId, {col: val}]` | 34x |
| `ApplyUndoActions` | `["ApplyUndoActions", [docActions...]]` | 26x |
| `AddRecord` | `["AddRecord", tableId, rowId\|null, {col: val}]` | 12x |
| `AddColumn` | `["AddColumn", tableId, colId, colInfo]` | 10x |
| `Calculate` | `["Calculate"]` | 4x |
| `RemoveStaleObjects` | `["RemoveStaleObjects"]` | 4x |
| `SetDisplayFormula` | `["SetDisplayFormula", tableId, colId, formula]` | 4x |
| `ModifyColumn` | `["ModifyColumn", tableId, colId, colInfo]` | 3x |
| `ConvertFromColumn` | `["ConvertFromColumn", tableId, colId, colInfo]` | 2x |
| `RemoveColumn` | `["RemoveColumn", tableId, colId]` | 2x |
| `BulkUpdateRecord` | `["BulkUpdateRecord", tableId, [rowIds], {col: [vals]}]` | 2x |
| `CopyFromColumn` | `["CopyFromColumn", ...]` | 1x |
| `BulkRemoveRecord` | `["BulkRemoveRecord", tableId, [rowIds]]` | 1x |
| `AddEmptyTable` | `["AddEmptyTable", null]` | 1x |
| `InitNewDoc` | `["InitNewDoc"]` | (new docs only) |
| `RemoveRecord` | `["RemoveRecord", tableId, rowId]` | (expected) |

---

### `fetch_table(table_id, formulas, query) → TableData`

Fetches a table's current data.

**Args:**
- `table_id`: string (e.g. `"Table1"`, `"Friends"`)
- `formulas`: bool (typically `true`)
- `query`: dict of filters (typically `{}`)

**Returns:** TableData tuple:
```json
["TableData", "Friends", [1, 2, 3, 4, 5, 6], {
  "manualSort": [1, 2, 3, 4, 5, 6],
  "Name": ["Roger", "Tom", "Sydney", "Bill", "Evan", "Mary"],
  "Favorite_Film": [2, 1, 4, 5, 2, 3],
  "Age": ["22", "25", "21", "33", "35", "19"]
}]
```

Format: `["TableData", tableId, [rowIds...], {colId: [values...]}]`

---

### `autocomplete(txt, table_id, col_id, row_id, user) → suggestions[]`

Returns formula autocomplete suggestions.

**Args:**
- `txt`: string — partial text typed by user
- `table_id`: string
- `col_id`: string
- `row_id`: int
- `user`: user dict (same as in apply_user_actions)

**Returns:** List of suggestion tuples:
```json
[
  [["IF", "(logical_expression, value_if_true, value_if_false)", true], null],
  [["IFERROR", "(value, value_if_error='')", true], null],
  ["IOError(", null],
  ["$Invalid", null]
]
```

---

### `create_migrations(all_tables, metadata_only?) → DocAction[]`

Generates migration actions to update schema to current version.

**Args:**
- `all_tables`: dict mapping table names to their TableData:
  ```json
  {
    "_grist_DocInfo": {"id": [1], "schemaVersion": [25], ...},
    "_grist_Tables": {...},
    ...
  }
  ```
- `metadata_only`: bool (optional, default false)

**Returns:** List of DocAction tuples to apply:
```json
[
  ["AddColumn", "_grist_Tables", "rawViewSectionRef", {"id": "rawViewSectionRef", "type": "Ref:_grist_Views_section", ...}],
  ["AddRecord", "_grist_Views_section", 14, {...}]
]
```

---

### `find_col_from_values(values, n, table_id) → matches[]`

Finds columns matching sample values (used for imports).

**Args:**
- `values`: list of sample values
- `n`: int — max matches
- `table_id`: string

**Returns:** list (empty if no match)

---

### `get_version() → int`

Returns the engine schema version number.

**Returns:** integer (e.g. `36`)

---

### Not Observed but Known from Code

These functions exist in the sandbox API but weren't triggered by our tests:

- `load_empty()` → null — Initialize empty document (new docs only)
- `load_done()` → null — Finalize loading (may not be called by server directly)
- `fetch_table_schema()` → string — Return generated Python schema code
- `fetch_meta_tables(formulas?)` → dict — Fetch all metadata tables
- `get_formula_error(table_id, col_id, row_id)` → encoded error
- `get_formula_prompt(table_id, col_id, description)` → dict
- `convert_formula_completion(completion)` → dict
- `parse_acl_formula(formula_text)` → dict

---

## DocAction Types (in stored/calc/undo results)

| DocAction | Format |
|-----------|--------|
| `AddRecord` | `["AddRecord", tableId, rowId, {col: val}]` |
| `BulkAddRecord` | `["BulkAddRecord", tableId, [rowIds], {col: [vals]}]` |
| `UpdateRecord` | `["UpdateRecord", tableId, rowId, {col: val}]` |
| `BulkUpdateRecord` | `["BulkUpdateRecord", tableId, [rowIds], {col: [vals]}]` |
| `RemoveRecord` | `["RemoveRecord", tableId, rowId]` |
| `BulkRemoveRecord` | `["BulkRemoveRecord", tableId, [rowIds]]` |
| `AddColumn` | `["AddColumn", tableId, colId, colInfo]` |
| `RemoveColumn` | `["RemoveColumn", tableId, colId]` |
| `RenameColumn` | `["RenameColumn", tableId, oldColId, newColId]` |
| `ModifyColumn` | `["ModifyColumn", tableId, colId, colInfo]` |
| `AddTable` | `["AddTable", tableId, [{id, type, isFormula, formula}]]` |
| `RemoveTable` | `["RemoveTable", tableId]` |
| `RenameTable` | `["RenameTable", oldTableId, newTableId]` |
| `ReplaceTableData` | `["ReplaceTableData", tableId, [rowIds], {col: [vals]}]` |

---

## Data Format: Columnar Parallel Arrays

All table data uses **columnar format** with parallel arrays:

```json
{
  "id": [1, 2, 3],
  "Name": ["Alice", "Bob", "Carol"],
  "Age": [30, 25, 40]
}
```

- `id` column is always present and contains integer row IDs
- All other arrays are parallel (same length as `id`)
- `null` represents missing/empty values
- Reference columns contain integer row IDs (0 = no reference)
- RefList columns contain JSON arrays of row IDs or null

---

## Minimum Viable Implementation

To serve as a working Grist data engine for opening/editing documents:

### Must Implement (9 functions):
1. `load_meta_tables` — accept columnar TableData, return table list
2. `load_table` — load table data
3. `initialize` — store doc URL, seed random
4. `get_table_stats` — return row/byte counts
5. `apply_user_actions` — the big one: apply actions, return ActionGroup
6. `fetch_table` — return table data in columnar format
7. `create_migrations` — can return empty list if schema is current
8. `get_version` — return schema version
9. `autocomplete` — can return empty list initially

### Must Handle (user action types, priority order):
1. `Calculate` — trigger full recalculation
2. `AddRecord` / `BulkAddRecord`
3. `UpdateRecord` / `BulkUpdateRecord`
4. `RemoveRecord` / `BulkRemoveRecord`
5. `AddTable` / `AddColumn` / `ModifyColumn` / `RemoveColumn`
6. `AddEmptyTable` — creates table with default columns A/B/C
7. `ApplyUndoActions` — replay stored undo actions (can defer)

### Must Return (ActionGroup structure):
```json
{
  "rowCount": {"total": N},
  "envelopes": [{"recipients": ["#ALL"]}],
  "stored": [[0, docAction], ...],
  "direct": [[0, bool], ...],
  "calc": [[0, docAction], ...],
  "undo": [[0, docAction], ...],
  "retValues": [value, ...],
  "rules": []
}
```

### Can Defer:
- `autocomplete` — return `[]`
- `create_migrations` — return `[]` (assume current schema)
- `find_col_from_values` — return `[]`
- `get_formula_error` — return null
- `fetch_table_schema` — return empty string
- ACL splitting (just use envelope 0 for everything)
- Undo tracking (return empty undo array)
