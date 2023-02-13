import json
import os
from typing import List
from builder import replace_dollar_attrs

from common import Cell, Column, RelativeEdge, Summary
from database import Database
from graph import addEdge, get_edges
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


  def formula(self, tableId, colId):
    try:
      return self.tables[tableId][colId]["formula"] if self.tables[tableId][colId]["isFormula"] else None
    except KeyError as e:
      print("Can't find formula for {} in {}".format(colId, tableId))
      raise e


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
      for (tableId,_,_) in self.summaries():
        self.db.update(f"delete from `{tableId}` where json_array_length(`group`) = 0")
    self.db.tran(cleanup)

    # Cleanup graph after actions
    cleanup_name = action[0] + "_cleanup"
    method = getattr(self, cleanup_name) if hasattr(self, cleanup_name) else None
    if method:
      method(action)

    return result


  def recalculate(self, limit=None):
    last_size = None
    read = 0
    while self.recalculateBatch():
      if "STATS" in os.environ or limit:
        length = self.db.query("select count(*) as cnt from recalc").fetchone()[0]
        print("Query length: {}".format(length))
        if limit:
          if last_size is None:
            last_size = length
            continue
          read += last_size - length
          if read >= limit:
            break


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
      result = self.evaluate(cell)
      if result == "retry":
        break
      self.db.apply(result)
      recalculated.add(cell)
    
    # Remove recalculated cells from recalc table
    self.removeFromRecalc(recalculated)

    return True


  def removeFromRecalc(self, recalculated):
    for cell in recalculated:
      self.db.update('''
        DELETE FROM recalc
        WHERE tableId = ? AND colId = ? AND rowId = ?
      ''', cell)


  def invalidate(self):
    try:
      # Insert records to summary tables that are not there yet
      for summary in self.summaries():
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

      self.db.update('''
        INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
        SELECT lTable as tableId, lColumn as colId, lRow as rowId
        FROM generic_graph
        JOIN changes ON changes.tableId = generic_graph.rTable AND changes.colId = generic_graph.rColumn AND changes.rowId = generic_graph.rRow
      ''')
      self.db.clear()
    except Exception as e:
      print(e)
      raise e

  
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


  def prepareScope(self):
    self.scope = Scope()
    self.scope.db = self.db
    self.scope.addSchema(self.tables)
    self.scope.addEdges(get_edges(self.db))


  def evaluate(self, cell):
    formula = self.formula(cell.tableId, cell.colId)
    try:
      self.scope.cell = cell
      result = self.scope.evaluate(formula)
      return result
    except UnresolvedCellError as e:
      addEdge(self.db, e.edge)
      return "retry"


  def AddTable(self, action):
    self.db.apply(action)
    self.readSchema()
    # If we added any formula columns, make it depend on id column.
    tableId = action[1]
    for colId, colInfo in self.tables[tableId].items():
      if colId != "_id" and colInfo.get("isFormula", False):
        addEdge(self.db, RelativeEdge(Column(tableId, colId), Column(tableId, "id")))


  def AddColumn(self, action: list):
    tableId = action[1]
    colId = action[2]
    colInfo = action[3]
    self.db.apply(action)
    self.readSchema()
    # If this is a formula column make it depend on id column.
    if colInfo.get("isFormula", False):
      addEdge(self.db, RelativeEdge(Column(tableId, colId), Column(tableId, "id")))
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
      for table in self.tables.keys():
        tableRef = self.tables[table]['_id']
        self.db.update(f'''
          INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
          SELECT '{table}', c.colId, t.id
          FROM {table} as t
          JOIN _grist_Tables_column as c on c.parentId = ? and c.isFormula = 1
          ''', (tableRef,))
    self.db.tran(inTran)


  def AddSummary(self, action):
    tableId = action[1]
    sourceTableId = action[2]
    columns = action[3]
    db = self.db
    def invoke():
      self.AddTable(['AddTable', tableId])
      # Fix source table reference
      sourceTableRef = db.query(f"SELECT id FROM _grist_Tables WHERE tableId = ?", (sourceTableId,)).fetchone()[0]
      db.update(f"UPDATE _grist_Tables SET summarySourceTable = ? WHERE tableId = ?", (sourceTableRef, tableId))

      # Add columns
      for colId in columns:
        sourceCol = db.query(f"SELECT id, type FROM _grist_Tables_column WHERE parentId = ? AND colId = ?", (sourceTableRef, colId)).fetchone()
        colInfo = {'type': sourceCol[1], "summarySourceCol": sourceCol[0]}
        self.AddColumn(['AddColumn', tableId, colId, colInfo])

      # Add unique constraint on summary table.
      colStatement = ", ".join(f"`{colId}` ASC" for colId in columns)
      db.update(f"CREATE UNIQUE INDEX `{tableId}_index` ON `{tableId}` ({colStatement})")

      # Add index on the source table.
      db.update(f"CREATE INDEX `{tableId}_{sourceTableId}` ON `{sourceTableId}` ({colStatement})")

      # Bring everything up to date, by generating insert statements for all the records in the source table.
      cols = ', '.join(f'`{colId}`' for colId in columns)
      db.update(f"INSERT INTO `{tableId}` ({cols}) SELECT {cols} FROM `{sourceTableId}` GROUP BY {cols}")

      filter = ', '.join(f'{colId}=${colId}' for colId in columns)

      # Add group by column
      self.AddColumn(['AddColumn', tableId, 'group', {
        'type': 'RefList:{0}'.format(sourceTableId),
        "isFormula": True,
        "formula": f'{sourceTableId}.lookupRecords({filter})'
      }])

      # Add all group column to the recalc
      db.update(f'''
        INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
        SELECT '{tableId}', 'group', id
        FROM {tableId}
      ''')

    db.tran(invoke)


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


  def summaries(self):
    tables = self.db.query('''
      SELECT t.tableId, s.tableId
      FROM _grist_Tables t
      JOIN _grist_Tables s ON s.id = t.summarySourceTable
    ''').fetchall()

    result: List[Summary] = []
    for tableId, sourceId in tables:
      cols = self.db.query(f'''
        SELECT colId FROM _grist_Tables_column
        WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?) AND summarySourceCol != 0
        ORDER by id 
      ''', (tableId,)).fetchall()
      result.append(Summary(tableId, sourceId, [x[0] for x in cols]))

    return result


  def __enter__(self):
    return self


  def __exit__(self, type, value, traceback):
    pass
