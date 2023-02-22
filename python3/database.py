import json
import sqlite3
from typing import Any, Dict, List, Tuple
from common import DEBUG, Cell, Edge, Mem, Summary, decode, esc, measure
from sqldatabase import SqlDatabase


class RowCache:

  __slots__ = ['db', 'table_row']

  def __init__(self, db):
    self.db: Database = db
    self.table_row = Mem(2)
  

  def resolve(self, cell: Cell):
    return self.prev(cell.tableId, cell.rowId, [cell.colId])[0]
  

  def add(self, tableId, rowId, data: Dict[str, Any]):
    row = {"id": rowId}
    cols = self.db.columns(tableId)
    for colId in cols.values():
      if colId not in data:
        row[colId] = None
    row.update(data)
    self.table_row[tableId][rowId] = row


  def read(self, tableId, rowId):
    if not rowId in self.table_row[tableId]:
      self.refresh(tableId, rowId)

  @measure
  def refresh(self, tableId, rowId):
    cols = self.db.columns(tableId)
    colNames = list(cols.values())
    data = self.db.query(f"SELECT {','.join(esc(x) for x in colNames)} FROM `{tableId}` WHERE rowId = ?", (rowId,)).fetchone()
    self.add(tableId, rowId, dict(zip(colNames, data)))

  def prev(self, tableId, rowId, keys) -> Tuple:
    self.read(tableId, rowId)
    return tuple(self.table_row[tableId][rowId][x] for x in keys)

  def delete(self, tableId, rowId):
    self.table_row[tableId].remove(rowId)

  def update(self, tableId: str, rowId: int, info: Dict[str, Any]):
    for key, value in info.items():
      self.table_row[tableId][rowId][key] = value


class Database(SqlDatabase):
  def __init__(self, filename = ':memory:', overwrite = False):
    super().__init__(filename, overwrite)
    self.row = RowCache(self)

  def ignore(self, sql, args=None):
    try:
      self.update(sql, args)
    except BaseException as error:
      if DEBUG:
        print("Ignoring error: " + str(error))

  def changes(self):
    result = self.query("SELECT tableId, colId, rowId FROM `changes`")
    return [Cell(x[0], x[1], x[2]) for x in result.fetchall()]


  def clear(self):
    self.update('DELETE FROM changes')


  def apply(self, action):
    name = getattr(self, action[0])
    return name(action)


  def prepare(self):
    super().prepare()
    self.update_summaries()


  def clear_cache(self):
    self.cache = dict()
    self.row = RowCache(self)


  @measure
  def resolve(self, cell: Cell):
    return self.query(f"select `{cell.colId}` from `{cell.tableId}` where id = ?", (cell.rowId,)).fetchone()[0]


  @measure
  def columns(self, tableId) -> Dict[int, str]:
    value = self.cache.get(('_columns', tableId))
    if value:
      return value
    value = self.query('''
      SELECT id, colId FROM _grist_Tables_column
      WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?)
    ''', (tableId,))
    value = {x[0]: x[1] for x in value.fetchall()}
    self.cache[('_columns', tableId)] = value
    return value

  
  def tables(self):
    value = self.cache.get('_tables')
    if value:
      return value
    value = self.query('''
      SELECT id, tableId FROM _grist_Tables
    ''')
    value = {x[0]: x[1] for x in value.fetchall()}
    self.cache['_tables'] = value
    return value


  @measure
  def colId(self, colRef: int) -> str:
    try:
      id = self.cache.get(('colId', colRef))
      if id:
        return id

      id = self.query(f'''
        select colId from _grist_Tables_column c
        where c.id = ?
      ''', (colRef,)).fetchone()[0]

      self.cache[('colId', colRef)] = id

      return id
    except:
      raise

  @measure
  def tableId(self, colRef: int) -> str:
    try:

      id = self.cache.get(('tableId', colRef))
      if id:
        return id

      id =  self.query(f'''
        select t.tableId from _grist_Tables_column c
        join _grist_Tables t on t.id = c.parentId
        where c.id = ?
      ''', (colRef,)).fetchone()[0]

      self.cache[('tableId', colRef)] = id

      return id
    except:
      raise

  @measure
  def colRef(self, tableId: str, colId: str) -> int:
    assert type(tableId) == str and type(colId) == str
    try:
      ref = self.cache.get(f'_colRef_{tableId}_{colId}')
      if ref:
        return ref

      ref = self.query(f'''
        select c.id from _grist_Tables_column c
        join _grist_Tables t on t.id = c.parentId and t.tableId = ?
        where c.colId = ?
      ''', (tableId, colId)).fetchone()

      if not ref:
        raise Exception(f'No such column: {tableId}.{colId}')

      self.cache[f'_colRef_{tableId}_{colId}'] = ref[0]

      return ref[0]
    except:
      raise



  @measure
  def siblingRef(self, colRef: int, colId: str) -> int:
    ref = self.cache.get(f'_siblingRef_{colRef}_{colId}')
    if ref:
      return ref

    ref = self.query(f'''
      select c2.id from _grist_Tables_column c2
      join _grist_Tables_column c1 on c1.parentId = c2.parentId and c1.id = ?
      where c2.colId = ?
    ''', (colRef, colId)).fetchone()[0]

    self.cache[f'_siblingRef_{colRef}_{colId}'] = ref

    return ref


  @measure
  def summaries(self):
    tables = self.query('''
      SELECT t.tableId, s.tableId
      FROM _grist_Tables t
      JOIN _grist_Tables s ON s.id = t.summarySourceTable
    ''').fetchall()

    result: List[Summary] = []
    for tableId, sourceId in tables:
      cols = self.query(f'''
        SELECT colId FROM _grist_Tables_column
        WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?) AND summarySourceCol != 0
        ORDER by id 
      ''', (tableId,)).fetchall()
      result.append(Summary(tableId, sourceId, [x[0] for x in cols]))

    return result


  def AddTable(self, action):
    tableId = action[1]
    def invoke():
      self.update(f"CREATE TABLE `{tableId}` (id INTEGER PRIMARY KEY)")
      self.update(f"INSERT INTO _grist_Tables (tableId) VALUES (?)", (tableId,))
      self.AddColumn(['AddColumn', tableId, 'id', {}])
      if len(action) == 2:
        return
      # Add any other columns from the dict in action[2]
      for colId, colInfo in action[2].items():
        self.AddColumn(['AddColumn', tableId, colId, colInfo])
    self.tran(invoke)
    self.clear_cache()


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
      if colId != 'id':
        self.update(f"ALTER TABLE `{tableId}` ADD COLUMN `{colId}` {dbType}")
      self.updateMany('''
      INSERT INTO _grist_Tables_column (parentId, colId, type, formula, isFormula, summarySourceCol) VALUES (
        (SELECT id FROM _grist_Tables WHERE tableId = ?), ?, ?, ?, ?, ?
      )
      ''', [(tableId, colId, type, formula, isFormula, summarySourceCol)])

      # Create index on this column
      if colId != 'id' and type.startswith('Ref:'):
        self.update(f"CREATE INDEX `{tableId}_{colId}` ON `{tableId}` (`{colId}`)")

      self.clear_cache()

    self.tran(invoke)


  @measure
  def AddRecord(self, action):
    tableId = action[1]
    info = dict(action[3])
    cols = ', '.join(f'`{col}`' for col in info.keys())
    vals = ', '.join('?' for _ in info.keys())
    values = list(convert(val) for val in info.values())
    def invoke():
      rowId = self.update(f"INSERT INTO `{tableId}` ({cols}) VALUES ({vals})", values).lastrowid
      changed = tuple((self.colRef(tableId, colId), rowId) for colId in info.keys()) + ((self.colRef(tableId, 'id'), rowId),)
      self.updateMany(f"INSERT OR IGNORE INTO `changes` (colRef, rowId) VALUES (?, ?)", changed)
      # self.row.add(tableId, rowId, info)
      return rowId
    return self.tran(invoke)




  def UpdateRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    info = action[3]
    keys = info.keys()
    cols_up = ', '.join(f'`{col}` = ?' for col in keys)
    values = list(convert(val) for val in info.values())

    @measure
    def doUpdateRecord():
      # prev = self.row.prev(tableId, rowId, keys)
      prev = tuple(self.resolve(Cell(tableId, colId, rowId)) for colId in keys)
      if prev == tuple(values):
        return
      self.update(f"UPDATE `{tableId}` SET {cols_up} WHERE id = ?", values + [rowId])
      changed = [(self.colRef(tableId, colId), rowId) for index, colId in enumerate(keys) if prev[index] != values[index]]
      if changed:
        self.updateMany(f"INSERT OR IGNORE INTO `changes` (colRef, rowId) VALUES (?, ?)", changed)
      # self.row.update(tableId, rowId, info)
    self.tran(doUpdateRecord)


  @measure
  def DeleteRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    def invoke():
      self.update(f"DELETE FROM `{tableId}` WHERE id = ?", (rowId,))
      # self.row.delete(tableId, rowId)
    self.tran(invoke)


  def AddSummary(self, action):
    tableId = action[1]
    sourceTableId = action[2]
    columns = action[3]
    db = self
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

      filter = ', '.join(f'{colId}=${colId}' for colId in columns)

      # Add group by column
      self.AddColumn(['AddColumn', tableId, 'group', {
        'type': 'RefList:{0}'.format(sourceTableId),
        "isFormula": True,
        "formula": f'{sourceTableId}.lookupRecords({filter})'
      }])

      self.update_summaries()

    self.clear_cache()
    db.tran(invoke)
    self.clear_cache()


  def update_summaries(self):
    # Fix up summary tables
    for summary in self.summaries():
      tableId = summary.tableId
      columns = summary.columns
      
      # Create missing indexes

      # First on the summary table itself
      colStatement = ", ".join(f"`{colId}`" for colId in columns)
      self.ignore(f"DROP INDEX `{tableId}_index`")
      self.update(f"CREATE UNIQUE INDEX `{tableId}_index` ON `{tableId}` ({colStatement})")

      # Then on the source table
      sourceId = summary.sourceId

      # Add index on the source table.
      self.ignore(f"DROP INDEX `{tableId}_{sourceId}`")
      self.update(f"CREATE INDEX `{tableId}_{sourceId}` ON `{sourceId}` ({colStatement})")

      filter = ', '.join(f'{colId}=${colId}' for colId in columns)

      # Fix up group by columns
      tableRef = self.query(f"SELECT id FROM _grist_Tables WHERE tableId = ?", (tableId,)).fetchone()[0]
      self.update(f'UPDATE _grist_Tables_column SET formula = ? WHERE parentId = ? AND colId = ?', (f'{sourceId}.lookupRecords({filter})', tableRef, 'group'))

      # Add index on the group column
      self.ignore(f"DROP INDEX `{tableId}_group`")
      self.update(f"CREATE INDEX `{tableId}_group` ON `{tableId}` (json_array_length(`group`))")


def convert(val):
  if isinstance(val, list):
    return json.dumps(val)
  return val


def migrate(file):
  conn = sqlite3.connect(file)
  try:
    cursor = conn.cursor()
    cursor.execute("begin")

    # Grist doesn't have id columns, need to add them manually.


    # Read each column and encode all list to JSON arrays
    tables = cursor.execute("SELECT id, tableId FROM _grist_Tables").fetchall()
    for id, tableId in tables:

      # Add id column
      cursor.execute(f'''
        INSERT INTO _grist_Tables_column (parentId, colId, type, isFormula, formula)
        VALUES (?, 'id', 'Int', False, '')
      ''', (id,))

      columns = cursor.execute("SELECT colId, type FROM _grist_Tables_column WHERE parentId = ?", (id,)).fetchall()
      for colId, colType in columns:
        if colType.startswith('Ref:'):
          # Add index on this column
          cursor.execute(f"CREATE INDEX IF NOT EXISTS `{tableId}_{colId}` ON `{tableId}` (`{colId}`)")
        for rowId, val in cursor.execute(f"SELECT id, `{colId}` FROM `{tableId}`").fetchall():
          if type(val) == bytes:
            decoded = decode(val)
            if type(decoded) == list:
              cursor.execute(f"UPDATE `{tableId}` SET `{colId}` = ? WHERE id = ?", (json.dumps(decoded), rowId))
    # Close the connection to the database
    cursor.execute("commit")
    cursor.close()
  except:
    conn.rollback()
    raise
  finally:
    conn.close()
  conn.close()