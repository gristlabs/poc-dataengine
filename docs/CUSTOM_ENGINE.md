# Using a Custom Data Engine in Grist

This document explains how Grist's data engine works, where the plug points are, and how to swap in a custom engine implementation.

---

## How Grist Launches the Data Engine

The chain from server startup to a running Python sandbox:

```
ActiveDoc._makeEngine()
  → createSandbox({server, docId, ...})
    → server.create.NSandbox(options)           // ICreate.ts line 164
      → createSandbox("unsandboxed", options)   // NSandbox.ts
        → new NSandboxCreator({flavor}).create(options)
          → new NSandbox(options, unsandboxed)   // unsandboxed spawner
            → spawn(python, [main.py], {env: {PYTHONPATH: ...}})
```

The key function is `unsandboxed()` in `NSandbox.ts` (line 829). It:

1. Resolves paths via `getAbsolutePaths()`:
   - `paths.main` = `<cwd>/sandbox/grist/main.py` (the entry point)
   - `paths.engine` = `<cwd>/sandbox/grist` (PYTHONPATH)
2. Finds Python via `findPython()` (checks `GRIST_SANDBOX` env, then `sandbox_venv3/bin/python3`, then system python)
3. Spawns: `python3 <paths.main>` with `PYTHONPATH=<paths.engine>` and `PIPE_MODE=minimal`

The spawned process communicates via **marshal-serialized messages on stdin/stdout**. The protocol is defined in `sandbox/grist/sandbox.py`.

---

## Existing Configuration Points

Grist already has these environment variables:

| Variable | Purpose |
|----------|---------|
| `GRIST_SANDBOX` | Path to python binary (overrides auto-detection) |
| `GRIST_SANDBOX_FLAVOR` | Sandbox type: `unsandboxed`, `gvisor`, `docker`, `macSandboxExec`, `pyodide` |

But there's **no way to change the entry point script** or the PYTHONPATH without modifying code. The path `sandbox/grist/main.py` is hardcoded in `getAbsolutePaths()`.

---

## Option A: Environment Variable Override (Simplest)

Add two new environment variables to override the entry point and engine path.

### Changes Required

**File: `grist-core/app/server/lib/NSandbox.ts`**

In `getAbsolutePaths()` (line ~1249), change:

```typescript
// BEFORE:
return {
  sandboxDir,
  importDir: options.importDir,
  main: path.join(sandboxDir, "grist/main.py"),
  engine: path.join(sandboxDir, "grist"),
};

// AFTER:
return {
  sandboxDir,
  importDir: options.importDir,
  main: process.env.GRIST_ENGINE_ENTRY || path.join(sandboxDir, "grist/main.py"),
  engine: process.env.GRIST_ENGINE_PATH || path.join(sandboxDir, "grist"),
};
```

### Usage

```bash
# Point to your custom engine
export GRIST_SANDBOX_FLAVOR=unsandboxed
export GRIST_SANDBOX=/usr/bin/python3
export GRIST_ENGINE_ENTRY=/path/to/my_engine/main.py
export GRIST_ENGINE_PATH=/path/to/my_engine

# Start Grist
node _build/stubs/app/server/server.js
```

Your `main.py` must:
1. Import and use `sandbox.py` (can copy from `grist-core/sandbox/grist/sandbox.py`)
2. Register the required functions (see Protocol section below)
3. Call `sandbox.run()` to enter the message loop

### Minimal `main.py` Skeleton

```python
import os
import sys
import marshal

# The sandbox module handles marshal pipe communication
from sandbox import get_default_sandbox

def run(sandbox):
    # Your engine instance
    engine = MyEngine()

    def export(func):
        sandbox.register(func.__name__, func)

    @export
    def get_version():
        return 36  # Must match SCHEMA_VERSION

    @export
    def initialize(doc_url):
        pass

    @export
    def create_migrations(all_tables, metadata_only=False):
        return []

    @export
    def load_meta_tables(meta_tables, meta_columns):
        return engine.load_meta_tables(meta_tables, meta_columns)

    @export
    def load_table(table_name, table_data):
        engine.load_table(table_name, table_data)

    @export
    def get_table_stats():
        return engine.get_table_stats()

    @export
    def apply_user_actions(action_reprs, user=None):
        return engine.apply_user_actions(action_reprs, user)

    @export
    def fetch_table(table_id, formulas=True, query=None):
        return engine.fetch_table(table_id, formulas, query)

    @export
    def autocomplete(txt, table_id, column_id, row_id, user):
        return []

    @export
    def find_col_from_values(values, n, opt_table_id):
        return []

    @export
    def get_formula_error(table_id, col_id, row_id):
        return None

    @export
    def fetch_table_schema():
        return ""

    @export
    def fetch_meta_tables(formulas=True):
        return {}

    @export
    def parse_acl_formula(formula):
        return {"type": "Const", "value": True}

    sandbox.run()

def main():
    run(get_default_sandbox())

if __name__ == "__main__":
    main()
```

---

## Option B: Custom Sandbox Flavor (More Robust)

Add a new `custom` sandbox flavor that takes a full command line.

### Changes Required

**File: `grist-core/app/server/lib/NSandbox.ts`**

Add a new spawner function after `unsandboxed()`:

```typescript
function custom(options: ISandboxOptions): SandboxProcess {
  // GRIST_ENGINE_CMD is the full command to run, e.g.:
  //   "python3 /path/to/my_engine/main.py"
  //   "/path/to/my_engine/run.sh"
  const engineCmd = process.env.GRIST_ENGINE_CMD;
  if (!engineCmd) {
    throw new Error("GRIST_ENGINE_CMD must be set when using custom sandbox flavor");
  }
  const parts = engineCmd.split(/\s+/);
  const command = parts[0];
  const commandArgs = [
    ...parts.slice(1),
    ...(options.comment ? [options.comment] : []),
  ];
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PIPE_MODE: "minimal",
    ...(process.env.GRIST_ENGINE_PATH ? { PYTHONPATH: process.env.GRIST_ENGINE_PATH } : {}),
  };
  const child = spawn(command, commandArgs, {
    stdio: ["pipe", "pipe", "pipe"],
    env,
  });
  return {
    name: "custom",
    child,
    control: () => new DirectProcessControl(child, options.logMeta),
  };
}
```

Register it in `spawners` (line ~524):

```typescript
const spawners = {
  unsandboxed,
  docker,
  gvisor,
  macSandboxExec,
  pyodide,
  custom,        // <-- Add this
  skip: unsandboxed,
  sandboxed,
};
```

### Usage

```bash
export GRIST_SANDBOX_FLAVOR=custom
export GRIST_ENGINE_CMD="python3 /path/to/my_engine/main.py"
export GRIST_ENGINE_PATH="/path/to/my_engine"  # optional, sets PYTHONPATH

node _build/stubs/app/server/server.js
```

This approach is cleaner because:
- No assumptions about Python, virtualenvs, or directory structure
- The engine can be any program that speaks the marshal pipe protocol
- Could even be a non-Python process (Rust, Go, Node) if it implements marshal serialization

---

## The Protocol Contract

Your engine must implement these functions (registered via `sandbox.register()`):

### Required (9 functions)

| Function | Signature | Returns |
|----------|-----------|---------|
| `get_version` | `() → int` | Schema version (currently `36`) |
| `initialize` | `(doc_url: str) → None` | Set up document context |
| `create_migrations` | `(all_tables: dict, metadata_only: bool) → list` | Migration DocActions (can return `[]`) |
| `load_meta_tables` | `(tables_data: dict, columns_data: dict) → list[str]` | List of table names to load next |
| `load_table` | `(table_name: str, table_data: dict) → None` | Load one table |
| `get_table_stats` | `() → dict` | Row/byte counts per table |
| `apply_user_actions` | `(actions: list, user: dict) → ActionGroup` | Apply actions, return results |
| `fetch_table` | `(table_id: str, formulas: bool, query: dict) → TableData` | Fetch table data |
| `autocomplete` | `(txt, table_id, col_id, row_id, user) → list` | Formula suggestions (can return `[]`) |

### Optional (can stub)

| Function | Stub Return |
|----------|-------------|
| `find_col_from_values` | `[]` |
| `get_formula_error` | `None` |
| `fetch_table_schema` | `""` |
| `fetch_meta_tables` | `{}` |
| `parse_acl_formula` | `{"type": "Const", "value": True}` |
| `get_formula_prompt` | `{}` |
| `convert_formula_completion` | `{}` |

### Data Formats

**Table data** uses columnar parallel arrays:
```python
{
    "id": [1, 2, 3],
    "Name": ["Alice", "Bob", "Carol"],
    "Age": [30, 25, 40]
}
```

**TableData return format** (for `fetch_table`):
```python
["TableData", table_id, [row_ids], {col_id: [values]}]
```

**ActionGroup return format** (for `apply_user_actions`):
```python
{
    "rowCount": {"total": N, table_ref: count, ...},
    "envelopes": [{"recipients": ["#ALL"]}],
    "stored": [[0, doc_action], ...],
    "direct": [[0, True/False], ...],
    "calc": [[0, doc_action], ...],
    "undo": [[0, doc_action], ...],
    "retValues": [value_per_action, ...],
    "rules": []
}
```

See `docs/SANDBOX_PROTOCOL.md` for complete protocol documentation with examples.

---

## Communication: Marshal Pipe Protocol

The `sandbox.py` module handles all serialization. It uses Python's `marshal` module to encode/decode messages on stdin/stdout (in minimal pipe mode).

Message format:
- Each message is `marshal.dumps((msgCode, msgBody))` wrapped in another `marshal.dump()`
- Message codes: `None` = CALL, `True` = DATA, `False` = EXCEPTION
- CALL body: `[func_name, arg1, arg2, ...]`
- DATA body: the return value
- EXC body: error string

You don't need to implement this yourself — just copy `sandbox.py` from `grist-core/sandbox/grist/sandbox.py` and use it as-is.

---

## Testing Your Engine

1. Copy `sandbox.py` from grist-core into your engine directory
2. Implement the required functions
3. Apply one of the two code changes above (Option A or B)
4. Run the smoke test:

```bash
cd grist-core
GRIST_SANDBOX_FLAVOR=unsandboxed \
GRIST_ENGINE_ENTRY=/path/to/my_engine/main.py \
GRIST_ENGINE_PATH=/path/to/my_engine \
MOCHA_WEBDRIVER_HEADLESS=1 \
npm run test:smoke
```

5. If the smoke test passes, try the Formulas test:

```bash
GREP_TESTS="Formulas" npm run test:nbrowser
```

---

## Recommendation

**Start with Option A** (2 lines of code change). It's the fastest path to a working custom engine. Option B is better for production use but Option A is perfect for prototyping.

The hardest part is implementing `apply_user_actions` correctly — it needs to handle CRUD operations, formula recalculation, and return the ActionGroup structure. Start with a no-formula engine that just stores and retrieves data, then add formula evaluation incrementally.
