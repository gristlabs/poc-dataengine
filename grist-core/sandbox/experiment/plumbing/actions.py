"""
Shared constants and ActionCollector used by all engine implementations.
"""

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
