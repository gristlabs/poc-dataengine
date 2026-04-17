"""
Experimental engine — SQLite-backed storage, no formulas yet.

Same behavior as the dummy engine, but all data lives in SQLite
instead of in-memory dicts.
"""
import sys

from engine import Engine
from store import SqlStore


# All _grist_ metadata tables the server expects to load.
META_TABLES = [
    "_grist_ACLMemberships", "_grist_ACLPrincipals",
    "_grist_ACLResources", "_grist_ACLRules",
    "_grist_Attachments", "_grist_Cells",
    "_grist_DocInfo", "_grist_External_database",
    "_grist_External_table", "_grist_Filters",
    "_grist_Imports", "_grist_Pages",
    "_grist_REPL_Hist", "_grist_Shares",
    "_grist_TabBar", "_grist_TabItems",
    "_grist_TableViews", "_grist_Triggers",
    "_grist_Validations", "_grist_Views",
    "_grist_Views_section", "_grist_Views_section_field",
]


class ExperimentEngine(Engine):

    def __init__(self):
        self.db = SqlStore()

    # ── required methods ──────────────────────────────────────────

    def load_meta_tables(self, meta_tables, meta_columns):
        self.db.load_table("_grist_Tables", meta_tables)
        self.db.load_table("_grist_Tables_column", meta_columns)
        table_names = list(meta_tables.get("tableId", []))
        table_names.extend(META_TABLES)
        return table_names

    def load_table(self, table_name, table_data):
        self.db.load_table(table_name, table_data)

    def fetch_table(self, table_id, formulas=True, query=None):
        data = self.db.fetch_table(table_id)
        row_ids = data.pop("id", [])
        return ["TableData", table_id, row_ids, data]

    def get_table_stats(self):
        stats = {"num_user_tables": 0, "total": 0}
        # Read table list from _grist_Tables
        tables_data = self.db.fetch_table("_grist_Tables")
        for tid in tables_data.get("tableId", []):
            n = self.db.row_count(tid)
            stats[f"{tid}_rows"] = n
            stats["total"] += n
            stats["num_user_tables"] += 1
        return stats

    def apply_user_actions(self, actions, user=None):
        out = ActionCollector()

        for action in actions:
            name = action[0]
            handler = getattr(self, '_action_' + name, None)
            if handler:
                handler(action, out)
            else:
                sys.stderr.write(f"ExperimentEngine: unhandled action: {name}\n")
                out.ret(None)

        return out.result(self._row_count())

    # ── helpers ────────────────────────────────────────────────────

    def _row_count(self):
        rc = {"total": 0}
        tables_data = self.db.fetch_table("_grist_Tables")
        for tid in tables_data.get("tableId", []):
            n = self.db.row_count(tid)
            rc[tid] = n
            rc["total"] += n
        return rc

    # ── action handlers ───────────────────────────────────────────

    def _action_Calculate(self, action, out):
        out.ret(None)

    def _action_InitNewDoc(self, action, out):
        out.ret(None)

    def _action_RemoveStaleObjects(self, action, out):
        out.ret(None)

    def _action_SetDisplayFormula(self, action, out):
        out.ret(None)

    def _action_ConvertFromColumn(self, action, out):
        out.ret(None)

    def _action_CopyFromColumn(self, action, out):
        out.ret(None)

    def _action_ModifyColumn(self, action, out):
        out.store(action)
        out.ret(None)

    def _action_AddRecord(self, action, out):
        table_id, row_id, values = action[1], action[2], action[3] if len(action) > 3 else {}
        row_id = self.db.add_record(table_id, row_id, values)
        out.store(["AddRecord", table_id, row_id, values])
        out.undo(["RemoveRecord", table_id, row_id])
        out.ret(row_id)

    def _action_BulkAddRecord(self, action, out):
        table_id, row_ids, columns = action[1], action[2], action[3] if len(action) > 3 else {}
        actual = []
        for i, rid in enumerate(row_ids):
            vals = {c: columns[c][i] for c in columns}
            actual.append(self.db.add_record(table_id, rid, vals))
        out.store(["BulkAddRecord", table_id, actual, columns])
        out.undo(["BulkRemoveRecord", table_id, actual])
        out.ret(actual)

    def _action_UpdateRecord(self, action, out):
        table_id, row_id, values = action[1], action[2], action[3]
        old_values = self.db.update_record(table_id, row_id, values)
        out.store(["UpdateRecord", table_id, row_id, values])
        out.undo(["UpdateRecord", table_id, row_id, old_values])
        out.ret(row_id)

    def _action_BulkUpdateRecord(self, action, out):
        table_id, row_ids, columns = action[1], action[2], action[3]
        old_columns = {col: [] for col in columns}
        for i, rid in enumerate(row_ids):
            vals = {c: columns[c][i] for c in columns}
            old = self.db.update_record(table_id, rid, vals)
            for col in columns:
                old_columns[col].append(old.get(col))
        out.store(["BulkUpdateRecord", table_id, row_ids, columns])
        out.undo(["BulkUpdateRecord", table_id, row_ids, old_columns])
        out.ret(row_ids)

    def _action_RemoveRecord(self, action, out):
        table_id, row_id = action[1], action[2]
        old = self.db.remove_record(table_id, row_id)
        out.store(["RemoveRecord", table_id, row_id])
        out.undo(["AddRecord", table_id, row_id, old])
        out.ret(row_id)

    def _action_BulkRemoveRecord(self, action, out):
        table_id, row_ids = action[1], action[2]
        for rid in row_ids:
            self.db.remove_record(table_id, rid)
        out.store(["BulkRemoveRecord", table_id, row_ids])
        out.ret(row_ids)

    def _action_AddTable(self, action, out):
        table_id = action[1]
        col_specs = action[2] if len(action) > 2 else []
        col_ids = [c["id"] if isinstance(c, dict) else c for c in col_specs]
        self.db.create_table(table_id, col_ids)
        out.store(action)
        out.undo(["RemoveTable", table_id])
        out.ret(table_id)

    def _action_AddColumn(self, action, out):
        table_id, col_id = action[1], action[2]
        col_info = action[3] if len(action) > 3 else {}
        self.db.add_column(table_id, col_id)
        out.store(["AddColumn", table_id, col_id, col_info])
        out.undo(["RemoveColumn", table_id, col_id])
        out.ret(col_id)

    def _action_RemoveColumn(self, action, out):
        table_id, col_id = action[1], action[2]
        self.db.remove_column(table_id, col_id)
        out.store(action)
        out.ret(None)

    def _action_RenameColumn(self, action, out):
        table_id, old_col, new_col = action[1], action[2], action[3]
        self.db.rename_column(table_id, old_col, new_col)
        out.store(action)
        out.undo(["RenameColumn", table_id, new_col, old_col])
        out.ret(None)

    def _action_RemoveTable(self, action, out):
        self.db.drop_table(action[1])
        out.store(action)
        out.ret(None)

    def _action_RenameTable(self, action, out):
        old_id, new_id = action[1], action[2]
        self.db.rename_table(old_id, new_id)
        out.store(action)
        out.undo(["RenameTable", new_id, old_id])
        out.ret(None)

    def _action_ApplyUndoActions(self, action, out):
        sub = self.apply_user_actions(action[1])
        out.stored.extend(sub["stored"])
        out.calc.extend(sub["calc"])
        out.undos.extend(sub["undo"])
        out.directs.extend(sub["direct"])
        out.ret(None)

    def _action_AddEmptyTable(self, action, out):
        # Find unique table name
        table_id = "Table1"
        i = 1
        while self.db.has_table(table_id):
            i += 1
            table_id = f"Table{i}"

        col_specs = [
            {"id": "manualSort", "type": "ManualSortPos", "isFormula": False, "formula": ""},
            {"id": "A", "type": "Any", "isFormula": True, "formula": ""},
            {"id": "B", "type": "Any", "isFormula": True, "formula": ""},
            {"id": "C", "type": "Any", "isFormula": True, "formula": ""},
        ]

        # Create data table in SQLite
        self.db.create_table(table_id, [s["id"] for s in col_specs])

        # Allocate metadata IDs
        table_ref = self.db.next_id("_grist_Tables")
        col_ids = [self.db.next_id("_grist_Tables_column") for _ in col_specs]
        view_id = self.db.next_id("_grist_Views")
        tab_bar_id = self.db.next_id("_grist_TabBar")
        page_id = self.db.next_id("_grist_Pages")
        section_id = self.db.next_id("_grist_Views_section")
        raw_section_id = self.db.next_id("_grist_Views_section")
        card_section_id = self.db.next_id("_grist_Views_section")
        vis_cols = col_ids[1:]  # skip manualSort
        field_ids_1 = [self.db.next_id("_grist_Views_section_field") for _ in vis_cols]
        field_ids_2 = [self.db.next_id("_grist_Views_section_field") for _ in vis_cols]
        field_ids_3 = [self.db.next_id("_grist_Views_section_field") for _ in vis_cols]

        # Store metadata in SQLite
        self.db.add_record("_grist_Tables", table_ref, {"tableId": table_id, "primaryViewId": 0})
        for ci, spec in enumerate(col_specs):
            self.db.add_record("_grist_Tables_column", col_ids[ci],
                {"parentId": table_ref, "colId": spec["id"], "type": spec["type"],
                 "isFormula": spec["isFormula"], "formula": spec["formula"],
                 "label": spec["id"], "widgetOptions": "", "parentPos": ci + 1})
        self.db.add_record("_grist_Views", view_id, {"name": table_id, "type": "raw_data"})
        self.db.add_record("_grist_TabBar", tab_bar_id, {"viewRef": view_id, "tabPos": tab_bar_id})
        self.db.add_record("_grist_Pages", page_id, {"viewRef": view_id, "indentation": 0, "pagePos": page_id})

        # Emit doc actions
        out.store(["AddTable", table_id, col_specs])
        out.store(["AddRecord", "_grist_Tables", table_ref, {"tableId": table_id, "primaryViewId": 0}])
        out.store(["BulkAddRecord", "_grist_Tables_column", col_ids, {
            "colId": [s["id"] for s in col_specs], "type": [s["type"] for s in col_specs],
            "isFormula": [s["isFormula"] for s in col_specs], "formula": [s["formula"] for s in col_specs],
            "label": [s["id"] for s in col_specs], "widgetOptions": [""] * len(col_specs),
            "parentPos": list(range(1, len(col_specs) + 1)), "parentId": [table_ref] * len(col_specs),
        }])
        out.store(["AddRecord", "_grist_Views", view_id, {"name": table_id, "type": "raw_data"}])
        out.store(["AddRecord", "_grist_TabBar", tab_bar_id, {"viewRef": view_id, "tabPos": tab_bar_id}])
        out.store(["AddRecord", "_grist_Pages", page_id, {"viewRef": view_id, "indentation": 0, "pagePos": page_id}])
        out.store(["AddRecord", "_grist_Views_section", section_id,
            {"tableRef": table_ref, "parentKey": "record", "title": "", "borderWidth": 1,
             "defaultWidth": 100, "sortColRefs": "[]", "parentId": view_id}])
        out.store(["BulkAddRecord", "_grist_Views_section_field", field_ids_1,
            {"colRef": vis_cols, "parentId": [section_id]*len(vis_cols), "parentPos": field_ids_1}])
        out.store(["AddRecord", "_grist_Views_section", raw_section_id,
            {"tableRef": table_ref, "parentKey": "record", "title": "", "borderWidth": 1, "defaultWidth": 100}])
        out.store(["BulkAddRecord", "_grist_Views_section_field", field_ids_2,
            {"colRef": vis_cols, "parentId": [raw_section_id]*len(vis_cols), "parentPos": field_ids_2}])
        out.store(["AddRecord", "_grist_Views_section", card_section_id,
            {"tableRef": table_ref, "parentKey": "single", "title": "", "borderWidth": 1, "defaultWidth": 100}])
        out.store(["UpdateRecord", "_grist_Tables", table_ref, {"recordCardViewSectionRef": card_section_id}])
        out.store(["BulkAddRecord", "_grist_Views_section_field", field_ids_3,
            {"colRef": vis_cols, "parentId": [card_section_id]*len(vis_cols), "parentPos": field_ids_3}])
        out.store(["UpdateRecord", "_grist_Tables", table_ref,
            {"rawViewSectionRef": raw_section_id, "primaryViewId": view_id}])
        self.db.update_record("_grist_Tables", table_ref,
            {"rawViewSectionRef": raw_section_id, "primaryViewId": view_id,
             "recordCardViewSectionRef": card_section_id})

        out.ret({"id": table_ref, "table_id": table_id, "columns": ["A", "B", "C"],
                 "views": [{"id": view_id, "sections": [section_id]}]})


class ActionCollector:
    """Builds the ActionGroup dict that Grist expects."""

    def __init__(self):
        self.stored = []
        self.directs = []
        self.calc = []
        self.undos = []
        self.ret_values = []

    def store(self, doc_action, direct=True):
        self.stored.append([0, doc_action])
        self.directs.append([0, direct])

    def undo(self, doc_action):
        self.undos.append([0, doc_action])

    def ret(self, value):
        self.ret_values.append(value)

    def result(self, row_count):
        return {
            "rowCount": row_count,
            "envelopes": [{"recipients": ["#ALL"]}],
            "stored": self.stored,
            "direct": self.directs,
            "calc": self.calc,
            "undo": self.undos,
            "retValues": self.ret_values,
            "rules": [],
        }
