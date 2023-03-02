import json
import os
from typing import List, Set

from common import Cell, Edge, Node, measure
from database import Database
from graph import add_edge, generate_views
from common import replace_dollar_attrs
from .scope import Scope, UnresolvedCellError

class Engine:
  def __init__(self, db):
    if isinstance(db, str):
      db = Database(db)
    self.db: Database = db
    self.readSchema()
    self.scope = Scope()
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
    self.loop = 0
    read = 0
    while self.recalculateBatch():
      if "STATS" in os.environ or limit or True:
        length = self.db.query("select count(*) as cnt from recalc").fetchone()[0]
        if length > 100:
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

    if self.loop > 10:
      print("Loop: {}, Recalc: {}".format(self.loop, self.db.query("select count(*) as cnt from recalc").fetchone()[0]))

    # Prepare scope with a schema we have
    self.prepareScope()

    # Recalculated cells
    recalculated: Set[Node] = set()

    # Update cells
    for cell in nextCells:
      self.loop += 1
      if self.loop % 5000 == 0 and self.loop > 10:
        print("Loop: {}".format(self.loop))

      result = self.execute_formula(cell)
      if result == "retry":
        break
      self.db.apply(result)
      recalculated.add(cell)
    
    # Remove recalculated cells from recalc table
    self.removeFromRecalc(recalculated)

    return True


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
  def getNextCells(self):
    result = self.db.all('''
      select colRef, rowId from queue
      limit 100000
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
      return self.scope.evaluate(node, formula)
    except UnresolvedCellError as e:
      add_edge(self.db, e.edge)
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
