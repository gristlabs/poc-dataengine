import json
import os
from typing import List, Set

from common import Cell, Edge, Node, measure
from database import Database
from graph import add_edge, generate_views
from common import replace_dollar_attrs
from .scope import Scope, OrderCellError

'''
The main part of the engine. After applying action to the database, the engine will
generate a list of cells that need to be recalculated. This list is stored in the recalc
table. Then, it goes through the list and calculates the value of each cell.

Some database methods are overridden to provide a different behavior. For example, 
'''

class Engine:
  def __init__(self, db):
    if isinstance(db, str):
      db = Database(db)
    self.db: Database = db
    self.readSchema()
    self.scope = Scope()
    self.size = 1
    generate_views(db)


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
  def formula(self, node: Node):
    try:
      tableId = self.db.tableId(node.colRef)
      colId = self.db.colId(node.colRef)
      return self.tables[tableId][colId]["formula"] if self.tables[tableId][colId]["isFormula"] else None
    except KeyError as e:
      raise e


  @measure
  def apply(self, action):
    # Test if this is list of actions not a single action
    if isinstance(action[0], list):
      def apply_many():
        result_list = []
        for a in action:
          result_list.append(self.apply(a))
        return result_list
      return self.db.tran(apply_many)
    method = getattr(self, action[0]) if hasattr(self, action[0]) else None
    if not method:
      result = self.db.apply(action)
    else:
      result = method(action)

    if action[0] == "Calculate":
      self.size = 100000
    else:
      self.size = 1

    self.db.tran(self.recalculate)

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
    self.loop = 0
    while self.db.tran(self.recalculateBatch):
      pass


  @measure
  def recalculateBatch(self):
    # print("Loop: {}, Recalc: {}".format(self.loop, self.db.query("select count(*) as cnt from recalc").fetchone()[0]))
  
    # Invalidate all cells
    self.invalidate()

    # Get next batch to update
    nextCells = self.getNextCells(self.size)
    if not nextCells:
      return False

    # Prepare scope with a schema we have
    self.prepareScope()

    # Recalculated cells
    recalculated: Set[Node] = set()

    # Update cells
    for cell in nextCells:
      self.loop += 1
      if self.loop % 10_000 == 0 and self.loop > 10:
        print(f'Loop: {self.loop}, Recalc: {self.recalc_length()}')
      result = self.execute_formula(cell)
      if result == "retry":
        break
      self.db.apply(result)
      recalculated.add(cell)
    
    # Remove recalculated cells from recalc table
    self.removeFromRecalc(recalculated)

    return True


  def recalc_length(self):
    return self.db.query("select count(*) as cnt from recalc").fetchone()[0]


  @measure
  def removeFromRecalc(self, recalculated: Set[Node]):
    self.db.updateMany('''
      DELETE FROM recalc
      WHERE colRef = ? AND rowId = ?
    ''', recalculated)


  @measure
  def invalidate(self):
    self.invalidate_summaries()
    self.invalidate_cells()
    self.clear_changes()

  @measure
  def invalidate_cells(self):
    self.db.update('''
      INSERT OR IGNORE INTO recalc (colRef, rowId)
      SELECT distinct colRef, rowId
      FROM invalidated
    ''')

  @measure
  def clear_changes(self):
    self.db.clear()


  @measure
  def invalidate_summaries(self):
    # Insert records to summary tables that are not there yet
    for summary in self.db.summaries():
      columns: List[str] = summary.columns
      summary_tableId = summary.tableId
      tableId = summary.sourceId
      cols = ", ".join(f'T.`{c}`' for c in columns)
      cols_join = ", ".join(f'T.`{c}` = S.`{c}`' for c in columns)
      rows = self.db.query(f'''
        SELECT {cols} FROM `{tableId}` T
        LEFT JOIN `{summary_tableId}` S ON {cols_join}
        WHERE S.id IS NULL
        GROUP BY {cols}
      ''')
      for row in rows:
        self.AddRecord(['AddRecord', summary_tableId, None, dict(zip(columns, row))])
  

  @measure
  def getNextCells(self, count=10000):
    result = self.db.all(f'''
      select colRef, rowId from recalc rl
      where not exists (select 1 from generic g where g.lColumn = rl.colRef and g.lRow = rl.rowId)
      limit ({count})
    ''')
    return [Node(x[0], x[1]) for x in result]


  @measure
  def prepareScope(self):
    self.scope = Scope()
    self.scope.db = self.db
    self.scope.addSchema(self.tables)


  @measure
  def execute_formula(self, node: Node):
    formula = self.formula(node)
    assert type(formula) == str, "Formula is not a string: {}".format(formula)
    assert formula
    try:
      # print(f'Calculating {self.db.tableId(node.colRef)}.{self.db.colId(node.colRef)} {node.rowId}')
      return self.scope.evaluate(node, formula)
    except OrderCellError as e:
      # print(f'Waiting for a cell {self.db.tableId(e.edge.rColumn)}.{self.db.colId(e.edge.rColumn)} {e.edge.rRow}')
      return "retry"


  @measure
  def AddTable(self, action):
    self.db.apply(action)
    db = self.db
    tableId = action[1]
    self.readSchema()
    for colId, colInfo in self.tables[tableId].items():
      if colId != "_id" and colInfo.get("isFormula", False):
        add_edge(self.db, Edge(db.colRef(tableId, colId), 'n', db.colRef(tableId, "id"), 'n'))


  def BulkAddRecord(self, action):
    tableId = action[1]
    rowIds = action[2]
    result = []
    for idx, rowId in enumerate(rowIds):
      record = dict()
      for key in action[3].keys():
        record[key] = action[3][key][idx]
      result.append(self.db.apply(['AddRecord', tableId, rowId, record]))
    
    self.db.updateMany(f'''
      INSERT OR IGNORE INTO recalc (colRef, rowId)
      SELECT c.id, ?
      FROM _grist_Tables_column c WHERE c.parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?)
      AND c.isFormula = 1 AND c.formula != '' AND c.formula IS NOT NULL
    ''', [(rowId, tableId) for rowId in result])
    return result
  

  def AddRecord(self, action):
    rowId = self.db.apply(action)
    tableId = action[1]
    @measure
    def recalculate_formulas_in_new_row():
      # Add to recalc every formula column in this row
      self.db.update(f'''
        INSERT OR IGNORE INTO recalc (colRef, rowId)
        SELECT c.id, ?
        FROM _grist_Tables_column c WHERE c.parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?)
        AND c.isFormula = 1 AND c.formula != '' AND c.formula IS NOT NULL
      ''', (rowId, tableId))
    recalculate_formulas_in_new_row()
    return rowId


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
    if colInfo.get("isFormula", False) and colInfo.get('formula', ''):
      self.db.update(f'''
        INSERT OR IGNORE INTO recalc (colRef, rowId)
        SELECT c.id, T.id
        FROM `{tableId}` as T
        JOIN _grist_Tables_column c ON c.colId = ?
    ''', (colId,))

  
  def Calculate(self, action):
    # This is a special action that will recalculate all cells in the table
    # Get all formula columns from database
    def inTran():
      self.readSchema()
      self.db.update('DELETE FROM recalc')
      # Add every formula column to the recalc table
      for table in self.tables.keys():
        tableRef = self.tables[table]['_id']
        self.db.update(f'''
          INSERT OR IGNORE INTO recalc (colRef, rowId)
          SELECT c.id, T.id
          FROM {table} as T
          JOIN _grist_Tables_column as c on c.parentId = ? and c.isFormula = 1
          ''', (tableRef,))
    
    self.db.tran(inTran)


  def DeleteRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    assert isinstance(rowId, int)
    assert isinstance(tableId, str)
    # Before deleting the record, we need to invalidate all formulas that depend on it.
    # We will do it by adding to the recalc all columns that depend on this columns
    tableRef = self.tables[tableId]['_id']
    self.db.update(f'''
      INSERT OR IGNORE INTO changes (colRef, rowId)
      SELECT id, ?
      FROM _grist_Tables_column c WHERE parentId = ?
    ''', (rowId, tableRef))
    # Also add dummy id column so that any lookup is invalidated
    self.db.update(f'''
      INSERT OR IGNORE INTO changes (colRef, rowId)
      SELECT ?, ?
    ''', (-tableRef, rowId,))
    # Invalidate every listener
    self.invalidate_cells()
    self.clear_changes()
    # Now remove this row from the recalc table
    self.db.update(f'''
      DELETE FROM recalc
      WHERE rowId = ? and colRef IN (SELECT id FROM _grist_Tables_column c WHERE parentId = ?)
    ''', (rowId, tableRef))
    self.db.update(f'''
      DELETE FROM recalc
      WHERE rowId = ? and colRef = ?
    ''', (rowId, -tableRef))
    # And now we can delete the record
    self.db.apply(action)


  def DeleteRecord_cleanup(self, action):
    tableId = action[1]
    rowId = action[2]
    assert isinstance(rowId, int)
    assert isinstance(tableId, str)
    # Before deleting the record, we need to invalidate all formulas that depend on it.
    self.db.update(f'''
      DELETE FROM cell_graph
      WHERE lRow = ?
      AND lColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?))
    ''', (rowId, tableId))
    self.db.update(f'''
      DELETE FROM cell_graph
      WHERE rRow = ?
      AND rColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?))
    ''', (rowId, tableId))
    self.db.update(f'''
      DELETE FROM filter_graph
      WHERE lRow = ?
      AND lColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?))
    ''', (rowId, tableId))
    self.invalidate()
    self.db.apply(action)


  def __enter__(self):
    return self


  def __exit__(self, type, value, traceback):
    pass
