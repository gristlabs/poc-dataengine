"""
Minimal dummy engine — stores data in memory, no formulas.

This is a working reference implementation. Copy it, rename it, and start
replacing methods with your real logic.
"""
import json
import sys

from engine import Engine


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


class DummyEngine(Engine):
    """In-memory columnar store. No formula evaluation."""

    def __init__(self):
        # tableId → {"id": [...], "col1": [...], ...}
        self.tables = {}
        # tableId → next auto-increment row id
        self._next_row_id = {}

    # ── helpers ────────────────────────────────────────────────────

    def _next_id(self, table_id):
        rid = self._next_row_id.get(table_id, 1)
        self._next_row_id[table_id] = rid + 1
        return rid

    def _add_row(self, table_id, row_id, values):
        data = self.tables.setdefault(table_id, {"id": []})
        data["id"].append(row_id)
        for col, val in values.items():
            if col not in data:
                data[col] = [None] * (len(data["id"]) - 1)
            data[col].append(val)
        for col in data:
            if col != "id" and len(data[col]) < len(data["id"]):
                data[col].append(None)

    def _update_row(self, table_id, row_id, values):
        data = self.tables.get(table_id, {})
        ids = data.get("id", [])
        if row_id in ids:
            idx = ids.index(row_id)
            for col, val in values.items():
                if col not in data:
                    data[col] = [None] * len(ids)
                data[col][idx] = val

    def _remove_row(self, table_id, row_id):
        data = self.tables.get(table_id, {})
        ids = data.get("id", [])
        if row_id not in ids:
            return {}
        idx = ids.index(row_id)
        old = {col: data[col][idx] for col in data if col != "id"}
        for col in data:
            data[col].pop(idx)
        return old

    def _row_count(self):
        rc = {"total": 0}
        for tid, data in self.tables.items():
            if not tid.startswith("_grist_"):
                n = len(data.get("id", []))
                rc[tid] = n
                rc["total"] += n
        return rc

    # ── required methods ──────────────────────────────────────────

    def load_meta_tables(self, meta_tables, meta_columns):
        self.tables["_grist_Tables"] = meta_tables
        self.tables["_grist_Tables_column"] = meta_columns
        self._next_row_id["_grist_Tables"] = (max(meta_tables["id"]) + 1) if meta_tables.get("id") else 1
        self._next_row_id["_grist_Tables_column"] = (max(meta_columns["id"]) + 1) if meta_columns.get("id") else 1

        table_names = list(meta_tables.get("tableId", []))
        table_names.extend(META_TABLES)
        return table_names

    def load_table(self, table_name, table_data):
        self.tables[table_name] = table_data
        ids = table_data.get("id", [])
        self._next_row_id[table_name] = (max(ids) + 1) if ids else 1

    def fetch_table(self, table_id, formulas=True, query=None):
        data = self.tables.get(table_id, {"id": []})
        row_ids = data.get("id", [])
        columns = {k: v for k, v in data.items() if k != "id"}
        return ["TableData", table_id, row_ids, columns]

    def get_table_stats(self):
        stats = {"num_user_tables": 0, "total": 0}
        for tid, data in self.tables.items():
            n = len(data.get("id", []))
            stats[f"{tid}_rows"] = n
            stats[f"{tid}_bytes"] = len(str(data))
            stats["total"] += n
            if not tid.startswith("_grist_"):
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
                sys.stderr.write(f"DummyEngine: unhandled action: {name}\n")
                out.ret(None)

        return out.result(self._row_count())

    # ── action handlers ───────────────────────────────────────────
    #
    # Each handler receives (action, out) where `out` is an ActionCollector.
    # Call out.store(), out.ret(), out.undo() to build the ActionGroup.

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
        if row_id is None:
            row_id = self._next_id(table_id)
        self._add_row(table_id, row_id, values)
        out.store(["AddRecord", table_id, row_id, values])
        out.undo(["RemoveRecord", table_id, row_id])
        out.ret(row_id)

    def _action_BulkAddRecord(self, action, out):
        table_id, row_ids, columns = action[1], action[2], action[3] if len(action) > 3 else {}
        actual = [r if r is not None else self._next_id(table_id) for r in row_ids]
        for i, rid in enumerate(actual):
            vals = {c: columns[c][i] for c in columns}
            self._add_row(table_id, rid, vals)
        out.store(["BulkAddRecord", table_id, actual, columns])
        out.undo(["BulkRemoveRecord", table_id, actual])
        out.ret(actual)

    def _action_UpdateRecord(self, action, out):
        table_id, row_id, values = action[1], action[2], action[3]
        data = self.tables.get(table_id, {})
        ids = data.get("id", [])
        old_values = {}
        if row_id in ids:
            idx = ids.index(row_id)
            for col, val in values.items():
                old_values[col] = data.get(col, [None]*len(ids))[idx]
            self._update_row(table_id, row_id, values)
        out.store(["UpdateRecord", table_id, row_id, values])
        out.undo(["UpdateRecord", table_id, row_id, old_values])
        out.ret(row_id)

    def _action_BulkUpdateRecord(self, action, out):
        table_id, row_ids, columns = action[1], action[2], action[3]
        data = self.tables.get(table_id, {})
        ids = data.get("id", [])
        old_columns = {col: [] for col in columns}
        for i, rid in enumerate(row_ids):
            if rid in ids:
                idx = ids.index(rid)
                for col in columns:
                    old_columns[col].append(data.get(col, [None]*len(ids))[idx])
                    self._update_row(table_id, rid, {col: columns[col][i]})
            else:
                for col in columns:
                    old_columns[col].append(None)
        out.store(["BulkUpdateRecord", table_id, row_ids, columns])
        out.undo(["BulkUpdateRecord", table_id, row_ids, old_columns])
        out.ret(row_ids)

    def _action_RemoveRecord(self, action, out):
        table_id, row_id = action[1], action[2]
        old = self._remove_row(table_id, row_id)
        out.store(["RemoveRecord", table_id, row_id])
        out.undo(["AddRecord", table_id, row_id, old])
        out.ret(row_id)

    def _action_BulkRemoveRecord(self, action, out):
        table_id, row_ids = action[1], action[2]
        for rid in row_ids:
            self._remove_row(table_id, rid)
        out.store(["BulkRemoveRecord", table_id, row_ids])
        out.ret(row_ids)

    def _action_AddTable(self, action, out):
        table_id = action[1]
        col_specs = action[2] if len(action) > 2 else []
        data = {"id": []}
        for col in col_specs:
            col_id = col["id"] if isinstance(col, dict) else col
            data[col_id] = []
        self.tables[table_id] = data
        self._next_row_id[table_id] = 1
        out.store(action)
        out.undo(["RemoveTable", table_id])
        out.ret(table_id)

    def _action_AddColumn(self, action, out):
        table_id, col_id = action[1], action[2]
        col_info = action[3] if len(action) > 3 else {}
        data = self.tables.get(table_id, {"id": []})
        data[col_id] = [None] * len(data.get("id", []))
        out.store(["AddColumn", table_id, col_id, col_info])
        out.undo(["RemoveColumn", table_id, col_id])
        out.ret(col_id)

    def _action_RemoveColumn(self, action, out):
        table_id, col_id = action[1], action[2]
        self.tables.get(table_id, {}).pop(col_id, None)
        out.store(action)
        out.ret(None)

    def _action_RenameColumn(self, action, out):
        table_id, old_col, new_col = action[1], action[2], action[3]
        data = self.tables.get(table_id, {})
        if old_col in data:
            data[new_col] = data.pop(old_col)
        out.store(action)
        out.undo(["RenameColumn", table_id, new_col, old_col])
        out.ret(None)

    def _action_RemoveTable(self, action, out):
        self.tables.pop(action[1], None)
        out.store(action)
        out.ret(None)

    def _action_RenameTable(self, action, out):
        old_id, new_id = action[1], action[2]
        if old_id in self.tables:
            self.tables[new_id] = self.tables.pop(old_id)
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
        while table_id in self.tables:
            i += 1
            table_id = f"Table{i}"

        col_specs = [
            {"id": "manualSort", "type": "ManualSortPos", "isFormula": False, "formula": ""},
            {"id": "A", "type": "Any", "isFormula": True, "formula": ""},
            {"id": "B", "type": "Any", "isFormula": True, "formula": ""},
            {"id": "C", "type": "Any", "isFormula": True, "formula": ""},
        ]

        # Create data table
        self.tables[table_id] = {"id": [], "manualSort": [], "A": [], "B": [], "C": []}
        self._next_row_id[table_id] = 1

        # Allocate metadata IDs
        table_ref = self._next_id("_grist_Tables")
        col_ids = [self._next_id("_grist_Tables_column") for _ in col_specs]
        view_id = self._next_id("_grist_Views")
        tab_bar_id = self._next_id("_grist_TabBar")
        page_id = self._next_id("_grist_Pages")
        section_id = self._next_id("_grist_Views_section")
        raw_section_id = self._next_id("_grist_Views_section")
        card_section_id = self._next_id("_grist_Views_section")
        vis_cols = col_ids[1:]  # skip manualSort
        field_ids_1 = [self._next_id("_grist_Views_section_field") for _ in vis_cols]
        field_ids_2 = [self._next_id("_grist_Views_section_field") for _ in vis_cols]
        field_ids_3 = [self._next_id("_grist_Views_section_field") for _ in vis_cols]

        # Store metadata
        self._add_row("_grist_Tables", table_ref, {"tableId": table_id, "primaryViewId": 0})
        for ci, spec in enumerate(col_specs):
            self._add_row("_grist_Tables_column", col_ids[ci],
                {"parentId": table_ref, "colId": spec["id"], "type": spec["type"],
                 "isFormula": spec["isFormula"], "formula": spec["formula"],
                 "label": spec["id"], "widgetOptions": "", "parentPos": ci + 1})
        self._add_row("_grist_Views", view_id, {"name": table_id, "type": "raw_data"})
        self._add_row("_grist_TabBar", tab_bar_id, {"viewRef": view_id, "tabPos": tab_bar_id})
        self._add_row("_grist_Pages", page_id, {"viewRef": view_id, "indentation": 0, "pagePos": page_id})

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
        self._update_row("_grist_Tables", table_ref,
            {"rawViewSectionRef": raw_section_id, "primaryViewId": view_id,
             "recordCardViewSectionRef": card_section_id})

        out.ret({"id": table_ref, "table_id": table_id, "columns": ["A","B","C"],
                 "views": [{"id": view_id, "sections": [section_id]}]})


class ActionCollector:
    """Builds the ActionGroup dict that Grist expects from apply_user_actions."""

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
