import time
from typing import List, Set

from common import Cell, Edge, Node, measure
from common.common import DEBUG
from database import Database
from graph import add_edge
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
    self.last_full = True
    self.loop = 0
    self.start = time.time()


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
    # Prepare scope with a schema we have
    self.prepareScope()

    self.invalidate()

    prev = self.start

    while self.recalculateBatch():
      pass
    
    if self.start != prev:
      print('')


  @measure
  def recalculateBatch(self):
    # Get next batch to update
    nextCells = self.getNextCells()
    if not nextCells:
      if self.recalc_length() > 0:
        raise Exception("Recalc table is not empty")
      return False

    # Update cells
    for cell in nextCells:
      self.loop += 1
      if (self.loop % 30000 == 0 and self.loop > 1) or DEBUG:
        elapsed = time.time() - self.start
        speed = int(30000 / elapsed)
        print(f'Loop: {self.loop}, Recalc: {self.recalc_length()}, Cell: {self.db.colId(cell.colRef)}:{cell.rowId}, Speed {speed}c/s', end='\r')
        self.start = time.time()
      result = self.execute_formula(cell)
      if result == "retry":
        # Update this node seq
        self.increment_single(cell.colRef, cell.rowId)
      else:
        self.db.apply(result)
        self.removeFromRecalc(cell.colRef, cell.rowId)
        self.invalidate()
    
    return True


  def recalc_length(self):
    return self.db.query("select count(*) as cnt from recalc").fetchone()[0]


  @measure
  def removeFromRecalc(self, colRef, rowId):
    self.db.update('''
      DELETE FROM recalc
      WHERE colRef = ? AND rowId = ?
    ''', (colRef, rowId))
    self.decrease_listeners(colRef, rowId)


  @measure
  def invalidate(self):
    self.invalidate_summaries()
    self.invalidate_cells()
    self.clear_changes()

  
  @measure
  def calculate_indegree_full(self):
    self.db.update('''
      update recalc set seq = (
          SELECT COUNT(*) FROM (SELECT DISTINCT * FROM (
          SELECT r2.colRef, r2.rowId FROM cell_graph g
          JOIN recalc r2 ON g.rColumn = r2.colRef AND g.rRow = r2.rowId
          WHERE g.lColumn = recalc.colRef AND g.lRow = recalc.rowId

          UNION ALL

          SELECT rr.colRef, rr.rowId FROM cell_graph g
          JOIN recalc rr ON g.rColumn = rr.colRef AND g.lRow = 0
          JOIN recalc rl on rr.rowId = rl.rowId and g.lColumn = rl.colRef
          WHERE g.lColumn = recalc.colRef AND rl.rowId = recalc.rowId

          UNION ALL

          SELECT r2.colRef, r2.rowId FROM filter_graph g
          JOIN recalc r2 ON g.rColumn = r2.colRef
          WHERE g.lColumn = recalc.colRef AND g.lRow = recalc.rowId
        ))
      )
      where seq is null
    ''')

  @measure
  def invalidate_cells(self):
    self.add_to_recalc()

    # Now for every added cell increment its listeners and calculate dependencies count
    for (colRef, rowId) in self.db.all('select colRef, rowId from recalc where `seq` is null'):
      # Now increment every listener
      self.calculate_indegree(colRef, rowId)

      self.increment_listeners(colRef, rowId)

    # self.calculate_indegree_full()


  def increment_single(self, colRef, rowId):
    self.db.update('update recalc set seq = seq + 1 where colRef = ? and rowId = ?', (colRef, rowId))


  @measure
  def increment_listeners(self, colRef, rowId):
    listeners = self.get_listeners(colRef, rowId)

    # print(f'For cell {colRef}:{rowId} found {len(listeners)} listeners')
    if listeners:
      self.db.updateMany('update recalc set seq = seq + 1 where colRef = ? and rowId = ?', listeners)

  
  @measure
  def get_listeners(self, colRef, rowId):
    listeners = self.db.all('''
      SELECT DISTINCT colRef, rowId FROM (
        -- Direct dependencies
        SELECT r.colRef, r.rowId FROM cell_graph g JOIN recalc r
        WHERE g.lColumn = r.colRef AND g.lRow = r.rowId
        AND   g.rColumn = :colRef  AND g.rRow = :rowId
        UNION ALL
        -- Identity dependencies
        SELECT rl.colRef, rl.rowId FROM cell_graph g CROSS JOIN recalc rl
        WHERE g.lColumn = rl.colRef AND g.lRow = 0
        AND  g.rColumn = :colRef AND g.rRow = 0
        AND  rl.rowId = :rowId
        UNION ALL
        -- Filter dependencies
        select r.colRef, r.rowId from filter_graph g join recalc r
        WHERE g.lColumn = r.colRef and g.lRow = r.rowId
        AND   g.rColumn = :colRef
      )
    ''', {"colRef":colRef, "rowId": rowId})

    return listeners
  

  @measure
  def decrease_listeners(self, colRef, rowId):
    listeners = self.get_listeners(colRef, rowId)

    # print(f'For cell {colRef}:{rowId} found {len(listeners)} listeners')
    if listeners:
      self.db.updateMany('update recalc set seq = seq - 1 where colRef = ? and rowId = ? and seq > 0', listeners)

  @measure
  def calculate_indegree(self, colRef, rowId):
    seq = self.db.query('''
      SELECT COUNT(DISTINCT *) FROM (
        SELECT r2.colRef, r2.rowId FROM cell_graph g
        JOIN recalc r2 ON g.rColumn = r2.colRef AND g.rRow = r2.rowId
        WHERE g.lColumn = ? AND g.lRow = ?

        UNION ALL

        SELECT rr.colRef, rr.rowId FROM cell_graph g
        JOIN recalc rr ON g.rColumn = rr.colRef AND g.lRow = 0
        JOIN recalc rl on rr.rowId = rl.rowId and g.lColumn = rl.colRef
        WHERE g.lColumn = ? AND rl.rowId = ?

        UNION ALL

        SELECT r2.colRef, r2.rowId FROM filter_graph g
        JOIN recalc r2 ON g.rColumn = r2.colRef
        WHERE g.lColumn = ? AND g.lRow = ?
      )
    ''', (colRef, rowId, colRef, rowId, colRef, rowId)).fetchone()[0]
    # print(f'For cell {colRef}:{rowId} found {seq} dependencies')
    self.db.update('update recalc set seq = ? where colRef = ? and rowId = ?', (seq, colRef, rowId))

  @measure
  def add_to_recalc(self):
    self.db.update('''
      INSERT OR IGNORE INTO recalc (colRef, rowId)
      SELECT g.lColumn, g.lRow
      FROM changes c
      CROSS JOIN cell_graph g ON c.colRef = g.rColumn AND c.rowId = g.rRow
      UNION ALL
      SELECT g.lColumn, g.lRow
      FROM changes c
      CROSS JOIN filter_graph g ON c.colRef = g.rColumn AND c.value = g.filter
      UNION ALL
      SELECT g.lColumn, c.rowId
      FROM changes c
      CROSS JOIN cell_graph g ON c.colRef = g.rColumn AND g.lRow = 0
    ''')


    # # Calculate dependencies count
    # self.db.update('''
    #   UPDATE recalc r
    #   SET seq = (
    #     SELECT COUNT(*) FROM (
    #       SELECT DISTINCT r2.colRef, r2.rowId FROM cell_graph g
    #       JOIN recalc r2 ON g.rColumn = r2.colRef AND g.rRow = r2.rowId
    #       WHERE g.lColumn = r.colRef AND g.lRow = r.rowId

    #       UNION

    #       SELECT DISTINCT r2.colRef, r2.rowId FROM filter_graph g
    #       JOIN recalc r2 ON g.rColumn = r2.colRef
    #       WHERE g.lColumn = r.colRef AND g.lRow = r.rowId
    #     )
    #   )
    #   WHERE seq IS NULL
    # ''')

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
      select colRef, rowId from recalc
      where seq = 0
      limit {count}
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
      # print(f'Waiting for a cell {self.db.tableId(e.edge.colRef)}.{self.db.colId(e.edge.colRef)} {e.edge.rowId}')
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
    def tran():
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
    self.db.tran(tran)
    return result
  

  def BulkUpdateRecord(self, action):
    tableId = action[1]
    rowIds = action[2]
    def tran():
      for idx, rowId in enumerate(rowIds):
        record = dict()
        for key in action[3].keys():
          record[key] = action[3][key][idx]
        self.db.apply(['UpdateRecord', tableId, rowId, record])
    self.db.tran(tran)
  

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
    # Also add dummy id column so that any lookup is invalidated
    self.db.update(f'''
      INSERT OR IGNORE INTO changes (colRef, rowId)
      SELECT ?, ?
    ''', (-tableRef, rowId,))
    # Now clear it from the graphs
    self.db.update(f'''
      DELETE FROM cell_graph
      WHERE (lColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = ?)
      AND lRow = ?) OR (rColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = ?) AND rRow = ?)
    ''', (tableRef, rowId, tableRef, rowId))
    # Now the same for filter_graph
    self.db.update(f'''
      DELETE FROM filter_graph
      WHERE (lColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = ?) AND lRow = ?) OR
      rColumn IN (SELECT id FROM _grist_Tables_column c WHERE parentId = ?)
    ''', (tableRef, rowId, tableRef))
  
    # Invalidate every listener
    self.invalidate_cells()
    self.clear_changes()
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
