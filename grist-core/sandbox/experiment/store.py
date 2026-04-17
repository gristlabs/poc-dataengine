"""
SQLite-backed columnar store for Grist table data.

Replaces in-memory dicts with a real database. Each Grist table becomes a SQLite table.
Schema metadata (_grist_Tables, _grist_Tables_column) is also stored in SQLite.
"""
import json
import sqlite3


class SqlStore:
    """Stores all table data in SQLite. Columnar in, columnar out."""

    def __init__(self, filename=":memory:"):
        self._sql = sqlite3.connect(filename)
        self._sql.isolation_level = None
        self._sql.execute('PRAGMA encoding="UTF-8"')
        self._sql.execute('PRAGMA journal_mode = WAL')
        self._sql.execute('PRAGMA synchronous = OFF')
        self._next_row_id = {}  # tableId -> next auto id

    def close(self):
        self._sql.close()

    # ── Table management ──────────────────────────────────────────

    def create_table(self, table_id, col_ids):
        """Create a SQLite table with the given columns."""
        cols = ", ".join(f'"{c}"' for c in col_ids if c != "id")
        self._sql.execute(f'CREATE TABLE IF NOT EXISTS "{table_id}" (id INTEGER PRIMARY KEY{", " + cols if cols else ""})')
        self._next_row_id[table_id] = 1

    def drop_table(self, table_id):
        self._sql.execute(f'DROP TABLE IF EXISTS "{table_id}"')
        self._next_row_id.pop(table_id, None)

    def rename_table(self, old_id, new_id):
        self._sql.execute(f'ALTER TABLE "{old_id}" RENAME TO "{new_id}"')
        self._next_row_id[new_id] = self._next_row_id.pop(old_id, 1)

    def add_column(self, table_id, col_id):
        try:
            self._sql.execute(f'ALTER TABLE "{table_id}" ADD COLUMN "{col_id}"')
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e).lower():
                raise

    def remove_column(self, table_id, col_id):
        try:
            self._sql.execute(f'ALTER TABLE "{table_id}" DROP COLUMN "{col_id}"')
        except sqlite3.OperationalError as e:
            if "no such column" not in str(e).lower():
                raise

    def rename_column(self, table_id, old_col, new_col):
        self._sql.execute(f'ALTER TABLE "{table_id}" RENAME COLUMN "{old_col}" TO "{new_col}"')

    def has_table(self, table_id):
        r = self._sql.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_id,)
        ).fetchone()
        return r is not None

    def table_columns(self, table_id):
        """Return list of column names for a table (excluding 'id')."""
        rows = self._sql.execute(f'PRAGMA table_info("{table_id}")').fetchall()
        return [r[1] for r in rows if r[1] != "id"]

    # ── Bulk load (columnar in) ───────────────────────────────────

    def load_table(self, table_id, data):
        """Load columnar data into a table. Creates the table if needed.

        Args:
            table_id: str
            data: {"id": [1,2,3], "Name": ["a","b","c"], ...}
        """
        ids = data.get("id", [])
        cols = {k: v for k, v in data.items() if k != "id"}

        if not self.has_table(table_id):
            self.create_table(table_id, list(cols.keys()))
        else:
            # Ensure all columns exist
            existing = set(self.table_columns(table_id))
            for c in cols:
                if c not in existing:
                    self.add_column(table_id, c)

        if not ids:
            self._next_row_id[table_id] = 1
            return

        # Bulk insert
        col_names = list(cols.keys())
        placeholders = ", ".join(["?"] * (len(col_names) + 1))
        col_list = ", ".join(['"id"'] + [f'"{c}"' for c in col_names])
        sql = f'INSERT OR REPLACE INTO "{table_id}" ({col_list}) VALUES ({placeholders})'

        rows = []
        for i, row_id in enumerate(ids):
            vals = [_encode(cols[c][i] if i < len(cols[c]) else None) for c in col_names]
            rows.append([row_id] + vals)

        self._sql.execute("BEGIN")
        self._sql.executemany(sql, rows)
        self._sql.execute("COMMIT")

        self._next_row_id[table_id] = max(ids) + 1

    # ── Fetch (columnar out) ──────────────────────────────────────

    def fetch_table(self, table_id):
        """Return table data in columnar format: {"id": [...], "col": [...]}."""
        if not self.has_table(table_id):
            return {"id": []}

        col_names = self.table_columns(table_id)
        cols_sql = ", ".join(['"id"'] + [f'"{c}"' for c in col_names])
        rows = self._sql.execute(f'SELECT {cols_sql} FROM "{table_id}" ORDER BY id').fetchall()

        result = {"id": []}
        for c in col_names:
            result[c] = []

        for row in rows:
            result["id"].append(row[0])
            for i, c in enumerate(col_names):
                result[c].append(_decode(row[i + 1]))

        return result

    def column_values(self, table_id, col_id):
        """Return all values of a single column as a list."""
        if not self.has_table(table_id):
            return []
        return [r[0] for r in self._sql.execute(f'SELECT "{col_id}" FROM "{table_id}" ORDER BY id').fetchall()]

    def row_count(self, table_id):
        if not self.has_table(table_id):
            return 0
        return self._sql.execute(f'SELECT COUNT(*) FROM "{table_id}"').fetchone()[0]

    # ── Single-row CRUD ───────────────────────────────────────────

    def next_id(self, table_id):
        rid = self._next_row_id.get(table_id, 1)
        self._next_row_id[table_id] = rid + 1
        return rid

    def add_record(self, table_id, row_id, values):
        """Insert a row. Returns the row_id used."""
        if row_id is None:
            row_id = self.next_id(table_id)

        col_names = list(values.keys())
        if not col_names:
            self._sql.execute(f'INSERT INTO "{table_id}" (id) VALUES (?)', (row_id,))
        else:
            cols_sql = ", ".join(['"id"'] + [f'"{c}"' for c in col_names])
            placeholders = ", ".join(["?"] * (len(col_names) + 1))
            vals = [row_id] + [_encode(values[c]) for c in col_names]
            self._sql.execute(f'INSERT INTO "{table_id}" ({cols_sql}) VALUES ({placeholders})', vals)

        if row_id >= self._next_row_id.get(table_id, 1):
            self._next_row_id[table_id] = row_id + 1

        return row_id

    def update_record(self, table_id, row_id, values):
        """Update a row. Returns dict of old values."""
        col_names = list(values.keys())
        cols_select = ", ".join(f'"{c}"' for c in col_names)
        old_row = self._sql.execute(
            f'SELECT {cols_select} FROM "{table_id}" WHERE id = ?', (row_id,)
        ).fetchone()
        old_values = {}
        if old_row:
            for i, c in enumerate(col_names):
                old_values[c] = _decode(old_row[i])
            set_clause = ", ".join(f'"{c}" = ?' for c in col_names)
            vals = [_encode(values[c]) for c in col_names] + [row_id]
            self._sql.execute(f'UPDATE "{table_id}" SET {set_clause} WHERE id = ?', vals)
        return old_values

    def remove_record(self, table_id, row_id):
        """Delete a row. Returns dict of old values."""
        cols = self.table_columns(table_id)
        if cols:
            cols_sql = ", ".join(f'"{c}"' for c in cols)
            old_row = self._sql.execute(
                f'SELECT {cols_sql} FROM "{table_id}" WHERE id = ?', (row_id,)
            ).fetchone()
            old_values = {c: _decode(old_row[i]) for i, c in enumerate(cols)} if old_row else {}
        else:
            old_values = {}
        self._sql.execute(f'DELETE FROM "{table_id}" WHERE id = ?', (row_id,))
        return old_values


_LIST_PREFIX = "\x00L:"

def _encode(val):
    """Encode a value for SQLite storage. Lists get a prefix to distinguish from strings."""
    if isinstance(val, list):
        return _LIST_PREFIX + json.dumps(val)
    return val


def _decode(val):
    """Decode a value from SQLite storage."""
    if isinstance(val, str) and val.startswith(_LIST_PREFIX):
        return json.loads(val[len(_LIST_PREFIX):])
    return val
