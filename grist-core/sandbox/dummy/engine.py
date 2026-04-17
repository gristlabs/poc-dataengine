"""
Engine base class — the contract between Grist and your data engine.

Subclass this and implement the methods marked with "raise NotImplementedError".
The rest have safe defaults you can override when ready.

Data format:
  Table data is always columnar dicts: {"id": [1,2,3], "Name": ["a","b","c"], ...}
  ActionGroup is the dict returned by apply_user_actions (see below).
"""


class Engine:

    # ══════════════════════════════════════════════════════════════════
    #  YOU MUST IMPLEMENT THESE
    # ══════════════════════════════════════════════════════════════════

    def load_meta_tables(self, meta_tables, meta_columns):
        """Called once when a document opens. Receives the schema.

        Args:
            meta_tables:  dict with parallel arrays from _grist_Tables
                          {"id": [1,2], "tableId": ["People","Tasks"], ...}
            meta_columns: dict with parallel arrays from _grist_Tables_column
                          {"id": [1,2,3], "parentId": [1,1,2], "colId": ["Name","Age","Title"], ...}

        Returns:
            list[str] — table names the server should send via load_table() next.
                        Must include user tables + all _grist_ meta tables.
        """
        raise NotImplementedError

    def load_table(self, table_name, table_data):
        """Called once per table after load_meta_tables.

        Args:
            table_name: str  (e.g. "People", "_grist_Views")
            table_data: dict with parallel arrays  {"id": [...], "col1": [...], ...}
        """
        raise NotImplementedError

    def fetch_table(self, table_id, formulas=True, query=None):
        """Return a table's data.

        Args:
            table_id: str
            formulas: bool — include formula column values
            query:    dict — column filters (usually {})

        Returns:
            ["TableData", table_id, [row_ids], {col_id: [values]}]
        """
        raise NotImplementedError

    def apply_user_actions(self, actions, user=None):
        """The big one. Apply a list of user actions and return results.

        Args:
            actions: list of action tuples, e.g.:
                     [["AddRecord", "Table1", None, {"A": 1}],
                      ["UpdateRecord", "Table1", 1, {"A": 2}]]
            user:    dict with user info (Name, Email, Access, ...) or None

        Returns:
            ActionGroup dict:
            {
                "rowCount":  {"total": N, ...},
                "envelopes": [{"recipients": ["#ALL"]}],
                "stored":    [[0, docAction], ...],   # actions to persist
                "direct":    [[0, bool], ...],        # was it a direct user action?
                "calc":      [[0, docAction], ...],   # formula recalculations
                "undo":      [[0, docAction], ...],   # reverse actions for undo
                "retValues": [value, ...],            # one return per input action
                "rules":     [],
            }

        Common action types you'll receive:
            ["Calculate"]
            ["AddEmptyTable", None]
            ["AddRecord", tableId, rowId|None, {col: val}]
            ["BulkAddRecord", tableId, [rowIds], {col: [vals]}]
            ["UpdateRecord", tableId, rowId, {col: val}]
            ["BulkUpdateRecord", tableId, [rowIds], {col: [vals]}]
            ["RemoveRecord", tableId, rowId]
            ["BulkRemoveRecord", tableId, [rowIds]]
            ["AddTable", tableId, [colSpecs]]
            ["AddColumn", tableId, colId, colInfo]
            ["RemoveColumn", tableId, colId]
            ["ModifyColumn", tableId, colId, colInfo]
            ["RenameColumn", tableId, oldColId, newColId]
            ["RemoveTable", tableId]
            ["RenameTable", oldTableId, newTableId]
            ["ApplyUndoActions", [docActions]]
            ["InitNewDoc"]
            ["RemoveStaleObjects"]
            ["SetDisplayFormula", ...]
            ["ConvertFromColumn", ...]
            ["CopyFromColumn", ...]
        """
        raise NotImplementedError

    # ══════════════════════════════════════════════════════════════════
    #  OPTIONAL — safe defaults, override when you need them
    # ══════════════════════════════════════════════════════════════════

    def initialize(self, doc_url):
        """Called after all tables are loaded. Store doc URL if needed."""
        pass

    def load_done(self):
        """Called after all tables are loaded (legacy, rarely used)."""
        pass

    def load_empty(self):
        """Called for brand-new empty documents."""
        pass

    def create_migrations(self, all_tables, metadata_only=False):
        """Return doc actions to migrate schema. Return [] if schema is current."""
        return []

    def get_table_stats(self):
        """Return row/byte counts per table. Used for diagnostics."""
        return {"num_user_tables": 0, "total": 0}

    def autocomplete(self, txt, table_id, column_id, row_id, user):
        """Return formula autocomplete suggestions. [] is fine."""
        return []

    def find_col_from_values(self, values, n, opt_table_id):
        """Find columns matching sample values (for imports). [] is fine."""
        return []

    def get_formula_error(self, table_id, col_id, row_id):
        """Return error details for a failed formula cell."""
        return None

    def fetch_table_schema(self):
        """Return generated Python code representing the schema."""
        return ""

    def fetch_meta_tables(self, formulas=True):
        """Return all _grist_ metadata tables."""
        return {}

    def parse_acl_formula(self, formula):
        """Parse an ACL rule formula."""
        return {"type": "Const", "value": True}

    def parse_predicate_formula(self, formula):
        """Parse a predicate formula."""
        return {"type": "Const", "value": True}

    def get_formula_prompt(self, table_id, col_id, description):
        """Get AI formula suggestion context."""
        return {}

    def convert_formula_completion(self, completion):
        """Convert AI formula completion to usable formula."""
        return {}
