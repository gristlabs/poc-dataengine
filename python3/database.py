import json
from typing import Any
from common import DEBUG, Cell
from sqldatabase import SqlDatabase

class Database(SqlDatabase):

  def changes(self):
    result = self.query("SELECT tableId, colId, rowId FROM `changes`")
    return [Cell(x[0], x[1], x[2]) for x in result.fetchall()]


  def clear(self):
    self.update('DELETE FROM changes')


  def apply(self, action):
    name = getattr(self, action[0])
    return name(action)


  def resolve(self, cell: Cell):
    return self.query("select `{}` from `{}` where id = {}".format(cell.colId, cell.tableId, cell.rowId)).fetchone()[0]


  def AddTable(self, action):
    tableId = action[1]
    def invoke():
      self.update(f"CREATE TABLE `{tableId}` (id INTEGER PRIMARY KEY)")
      self.update(f"INSERT INTO _grist_Tables (tableId) VALUES (?)", (tableId,))
      if len(action) == 2:
        return
      # Add any other columns from the dict in action[2]
      for colId, colInfo in action[2].items():
        self.AddColumn(['AddColumn', tableId, colId, colInfo])
    self.tran(invoke)


  def AddColumn(self, action):
    tableId = action[1]
    colId = action[2]
    colInfo = action[3]
    type = colInfo.get('type', 'Int')
    dbType = 'TEXT' if type == 'Text' else 'INTEGER'
    if type.startswith('RefList:'):
      dbType = 'JSON'
    formula = colInfo.get('formula', '')
    isFormula = colInfo.get('isFormula', False)
    summarySourceCol = colInfo.get('summarySourceCol', 0)
    def invoke():
      self.update(f"ALTER TABLE `{tableId}` ADD COLUMN `{action[2]}` {dbType}")
      self.updateMany('''
      INSERT INTO _grist_Tables_column (parentId, colId, type, formula, isFormula, summarySourceCol) VALUES (
        (SELECT id FROM _grist_Tables WHERE tableId = ?), ?, ?, ?, ?, ?
      )
      ''', [(tableId, colId, type, formula, isFormula, summarySourceCol)])
    self.tran(invoke)


  def AddRecord(self, action):
    tableId = action[1]
    info = dict(action[3])
    cols = ', '.join(f'`{col}`' for col in info.keys())
    vals = ', '.join('?' for _ in info.keys())
    values = list(convert(val) for val in info.values())
    def invoke():
      rowId = self.update(f"INSERT INTO `{tableId}` ({cols}) VALUES ({vals})", values).lastrowid
      changed = tuple((tableId, colId, rowId) for colId in info.keys()) + ((tableId, 'id', rowId),)
      self.updateMany(f"INSERT OR IGNORE INTO `changes` (tableId, colId, rowId) VALUES (?, ?, ?)", changed)
      return rowId
    return self.tran(invoke)
    

  def UpdateRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    info = dict(action[3])
    cols = ', '.join(f'`{col}`' for col in info.keys())
    cols_up = ', '.join((f'`{col}` = ?' for col in info.keys()))
    values = list(convert(val) for val in info.values())
    def invoke():
      prev = self.query(f"SELECT {cols} FROM `{tableId}` WHERE id = ?", (rowId,)).fetchone()
      if prev == tuple(values):
        return
      self.update(f"UPDATE `{tableId}` SET {cols_up} WHERE id = ?", values + [rowId])
      changed = [(tableId, colId, rowId) for index, colId in enumerate(info.keys()) if prev[index] != values[index]]
      if changed:
        self.updateMany(f"INSERT OR IGNORE INTO `changes` (tableId, colId, rowId) VALUES (?, ?, ?)", changed)
    self.tran(invoke)


  def DeleteRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    def invoke():
      self.update(f"DELETE FROM `{tableId}` WHERE id = ?", (rowId,))
    self.tran(invoke)


def convert(val):
  if isinstance(val, list):
    return json.dumps(val)
  return val