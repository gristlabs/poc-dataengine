import json
import os
from typing import List
from builder import replace_dollar_attrs

from common import Cell, Column, Edge, Summary, measure
from database import Database
from graph import addEdge, get_trigger_relative_edges
from scope import Scope, UnresolvedCellError

class Engine:
  def __init__(self, db):
    self.db: Database = db
    self.readSchema()
    self.scope = Scope()

  def readSchema(self):
    self.tables = {}
    for table in self.db.query('select * from _grist_Tables'):
      self.tables[table[1]] = {
        "_id": table[0],
      }
    for column in self.db.query('select id, parentId, colId, type, isFormula, formula from _grist_Tables_column'):
      tableId = next(tableId for tableId, table in self.tables.items() if table["_id"] == column[1])
      formula = column[5]
      formula = formula if not formula else replace_dollar_attrs(formula)
      self.tables[tableId][column[2]] = {
        "id": column[0],
        "colId": column[2],
        "parentId": column[1],
        "type": column[3],
        "isFormula": column[4],
        "formula": formula
      }


  @measure
  def formula(self, tableId, colId):
    try:
      return self.tables[tableId][colId]["formula"] if self.tables[tableId][colId]["isFormula"] else None
    except KeyError as e:
      print("Can't find formula for {} in {}".format(colId, tableId))
      raise e


  @measure
  def apply(self, action):
    # Test if this is list of actions not a single action
    if isinstance(action[0], list):
      result_list = []
      for a in action:
        result_list.append(self.apply(a))
      return result_list
    method = getattr(self, action[0]) if hasattr(self, action[0]) else None
    if not method:
      result = self.db.apply(action)
    else:
      result = method(action)
    self.recalculate()

    # Cleanup summaries tables
    def cleanup():
      for (tableId,_,_) in self.db.summaries():
        self.db.update(f"delete from `{tableId}` where json_array_length(`group`) = 0")
    self.db.tran(cleanup)

    # Cleanup graph after actions
    cleanup_name = action[0] + "_cleanup"
    method = getattr(self, cleanup_name) if hasattr(self, cleanup_name) else None
    if method:
      method(action)

    return result


  @measure
  def recalculate(self, limit=None):
    last_size = None
    read = 0
    while self.recalculateBatch():
      if "STATS" in os.environ or limit or True:
        length = self.db.query("select count(*) as cnt from recalc").fetchone()[0]
        if length != 0:
          print("Query length: {}".format(length))
        if limit:
          if last_size is None:
            last_size = length
            continue
          read += last_size - length
          if read >= limit:
            break


  @measure
  def recalculateBatch(self):
    return self.db.tran(self.recalculateBatchTran)


  def recalculateBatchTran(self):
    # Invalidate all cells
    self.invalidate()

    # Get next batch to update
    nextCells = self.getNextCells()
    if not nextCells:
      return False

    # Prepare scope with a schema we have
    self.prepareScope()

    # Recalculated cells
    recalculated = set()

    # Update cells
    for cell in nextCells:
      result = self.execute_formula(cell)
      if result == "retry":
        break
      self.db.apply(result)
      recalculated.add(cell)
    
    # Remove recalculated cells from recalc table
    self.removeFromRecalc(recalculated)

    return True


  @measure
  def removeFromRecalc(self, recalculated):
    for cell in recalculated:
      self.db.update('''
        DELETE FROM recalc
        WHERE tableId = ? AND colId = ? AND rowId = ?
      ''', cell)


  @measure
  def invalidate(self):
    self.invalidate_summaries()
    self.invalidate_cells()
    self.clear_changes()

  @measure
  def invalidate_cells(self):
    self.db.update('''
      INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
      SELECT lTable as tableId, lColumn as colId, lRow as rowId
      FROM generic_graph
      JOIN changes ON changes.tableId = generic_graph.rTable AND changes.colId = generic_graph.rColumn AND changes.rowId = generic_graph.rRow
    ''')

  @measure
  def clear_changes(self):
    self.db.clear()

  @measure
  def invalidate_summaries(self):
    # Insert records to summary tables that are not there yet
    for summary in self.db.summaries():
      columns: List[str] = summary.columns
      sum_table = summary.tableId
      source = summary.sourceId
      cols = ", ".join(f'`{c}`' for c in columns)
      self.db.update(f'''
        INSERT OR IGNORE INTO {sum_table} ({cols})
        SELECT {cols} FROM {source}
        GROUP BY {cols}
      ''')
      # Recalculate new rows
      self.db.update(f'''
        INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
        SELECT '{sum_table}' as tableId, 'group' as colId, id as rowId
        FROM `{sum_table}`
        WHERE `group` IS NULL
      ''')
  
  @measure
  def getNextCells(self):
    result = self.db.query('''
      select r1.tableId, r1.colId, r1.rowId from recalc r1
      where not exists (
        select 1 from recalc r2
        join order_graph o on o.rTable = r2.tableId and o.rColumn = r2.colId and o.rRow = r2.rowId
        where o.lTable = r1.tableId and o.lColumn = r1.colId and o.lRow = r1.rowId
      )
      limit 5000
    ''')
    return [Cell(x[0], x[1], x[2]) for x in result.fetchall()]


  @measure
  def prepareScope(self):
    self.scope = Scope()
    self.scope.db = self.db
    self.scope.addSchema(self.tables)
    self.scope.addEdges(get_trigger_relative_edges(self.db))


  @measure
  def execute_formula(self, cell):
    formula = self.formula(cell.tableId, cell.colId)
    assert type(formula) == str, "Formula is not a string: {}".format(formula)
    assert formula
    try:
      result = self.scope.evaluate(cell, formula)
      return result
    except UnresolvedCellError as e:
      addEdge(self.db, e.edge)
      return "retry"


  @measure
  def AddTable(self, action):
    self.db.apply(action)
    self.readSchema()
        # If we added any formula columns, make it depend on id column.
    tableId = action[1]
    for colId, colInfo in self.tables[tableId].items():
      if colId != "_id" and colInfo.get("isFormula", False):
        addEdge(self.db, Edge(Column(tableId, colId), '*', Column(tableId, "id"), 'n'))


  @measure
  def AddSummary(self, action: list):
    self.db.AddSummary(action)
    self.readSchema()


  @measure
  def AddColumn(self, action: list):
    tableId = action[1]
    colId = action[2]
    colInfo = action[3]
    self.db.apply(action)
    self.readSchema()
    # If this is a formula column make it depend on id column.
    if colInfo.get("isFormula", False):
      addEdge(self.db, Edge(Column(tableId, colId), '*', Column(tableId, "id"), 'n'))
      # Recalc whole column
      self.db.update(f'''
        INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
        SELECT '{tableId}', '{colId}', id
        FROM {tableId}
      ''')

  
  def Calculate(self, action):
    # This is a special action that will recalculate all cells in the table
    # Get all formula columns from database
    def inTran():
      self.readSchema()
      self.db.update('DELETE FROM recalc')
      # Clear every formula column
      for table in self.tables.keys():
        for key in self.tables[table].keys():
          if key != "_id" and self.tables[table][key].get("isFormula", False):
            self.db.update(f'''
              UPDATE {table}
              SET `{key}` = NULL
            ''')

      # Add every formula column to the recalc table
      for table in self.tables.keys():
        tableRef = self.tables[table]['_id']
        self.db.update(f'''
          INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
          SELECT '{table}', c.colId, t.id
          FROM {table} as t
          JOIN _grist_Tables_column as c on c.parentId = ? and c.isFormula = 1
          ''', (tableRef,))
    
    self.db.tran(inTran)


  def DeleteRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    assert isinstance(rowId, int)
    assert isinstance(tableId, str)
    # Before deleting the record, we need to invalidate all formulas that depend on it.
    self.db.update(f'''
      INSERT OR IGNORE INTO changes (tableId, colId, rowId)
      VALUES ('{tableId}', 'id', {rowId})
    ''')
    self.invalidate()
    self.db.apply(action)


  def DeleteRecord_cleanup(self, action):
    tableId = action[1]
    rowId = action[2]
    assert isinstance(rowId, int)
    assert isinstance(tableId, str)
    # Before deleting the record, we need to invalidate all formulas that depend on it.
    self.db.update(f'''
      DELETE FROM graph
      WHERE (lRow = ? AND lTable = ?) OR (rRow = ? AND rTable = ?)
    ''', (rowId, tableId, rowId, tableId))
    self.invalidate()
    self.db.apply(action)


  def __enter__(self):
    return self


  def __exit__(self, type, value, traceback):
    pass
