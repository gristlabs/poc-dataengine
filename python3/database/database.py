import json
import sqlite3
from typing import Any, Dict, List, Tuple
from common import DEBUG, Cell, Summary, decode, measure
from .sqldatabase import SqlDatabase


'''
Database part of the engine. Can apply doc actions but doesn't do the recalculation part.
Keeps track of cells that have changed.
'''
class Database(SqlDatabase):
  def __init__(self, filename=None, overwrite = False):
    super().__init__(filename, overwrite)

  def ignore(self, sql, args=None):
    try:
      self.update(sql, args)
    except BaseException as error:
      pass

  def clear(self):
    self.update('DELETE FROM changes')


  def apply(self, action):
    name = getattr(self, action[0])
    return name(action)


  def prepare(self):
    super().prepare()
    # This is not needed, should be part of the migrate script
    self.update_summaries()


  def clear_cache(self):
    '''
    Clear the schema cache. This is called after every schema action.
    '''
    self.schema_cache = dict()


  @measure
  def resolve(self, tableId, colId, rowId) -> Any:
    value = self.query(f"select `{colId}` from `{tableId}` where id = ?", (rowId,)).fetchone()
    if value is None:
      return value
    return value[0]


  @measure
  def columns(self, tableId) -> Dict[int, str]:
    value = self.schema_cache.get(('_columns', tableId))
    if value:
      return value
    value = self.query('''
      SELECT id, colId FROM _grist_Tables_column
      WHERE parentId = (SELECT id FROM _grist_Tables WHERE tableId = ?)
    ''', (tableId,))
    value = {x[0]: x[1] for x in value.fetchall()}
    self.schema_cache[('_columns', tableId)] = value
    return value

  
  def tables(self) -> Dict[int, str]:
    value = self.schema_cache.get('_tables')
    if value:
      return value
    value = self.all('''
      SELECT id, tableId FROM _grist_Tables
    ''')
    value = {x[0]: x[1] for x in value}
    self.schema_cache['_tables'] = value
    return value
  

  def tableRef(self, tableId):
    value = self.schema_cache.get(('_tableRe', tableId))
    if value:
      return value
    value = self.query('''
      SELECT id FROM _grist_Tables where tableId = ?
    ''', (tableId,))
    value = value.fetchone()[0]
    self.schema_cache[('_tableRef', tableId)] = value
    return value


  @measure
  def idColRef(self, colRef: int) -> int:
    '''
    Returns the id of the column that is the primary key for the table (identified by colRef)
    '''
    if colRef <= 0:
      return colRef
    id = self.schema_cache.get(('idColRef', colRef))
    if id:
      return id
    
    id = -self.tableRef(self.tableId(colRef))

    self.schema_cache[('idColRef', colRef)] = id

    return id
  

  @measure
  def colId(self, colRef: int) -> str:
    if colRef <= 0:
      return 'id'
    id = self.schema_cache.get(('colId', colRef))
    if id:
      return id
    
    id = self.query(f'''
      select colId from _grist_Tables_column c
      where c.id = ?
    ''', (colRef,)).fetchone()[0]

    self.schema_cache[('colId', colRef)] = id

    return id


  @measure
  def tableId(self, colRef: int) -> str:
    id = self.schema_cache.get(('tableId', colRef))
    if id:
      return id
    
    if colRef < 0:
      id = self.query(f'''
        select tableId from _grist_Tables
        where id = ?
      ''', (-colRef,)).fetchone()[0]
      self.schema_cache[('tableId', colRef)] = id
      return id

    id = self.query(f'''
      select t.tableId from _grist_Tables_column c
      join _grist_Tables t on t.id = c.parentId
      where c.id = ?
    ''', (colRef,)).fetchone()[0]

    self.schema_cache[('tableId', colRef)] = id
    return id

  @measure
  def colRef(self, tableId: str, colId: str) -> int:
    ref = self.schema_cache.get(f'_colRef_{tableId}_{colId}')
    if ref:
      return ref
    
    if colId == 'id':
      return -self.tableRef(tableId)

    ref = self.query(f'''
      select c.id from _grist_Tables_column c
      join _grist_Tables t on t.id = c.parentId and t.tableId = ?
      where c.colId = ?
    ''', (tableId, colId)).fetchone()

    if not ref:
      raise Exception(f'No such column: {tableId}.{colId}')

    self.schema_cache[f'_colRef_{tableId}_{colId}'] = ref[0]

    return ref[0]


  @measure
  def summaries(self):

    if self.schema_cache.get('_summaries', None) != None:
      return self.schema_cache['_summaries']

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


    self.schema_cache['_summaries'] = result
    return result


  def AddTable(self, action):
    tableId = action[1]
    def invoke():
      self.update(f"CREATE TABLE `{tableId}` (id INTEGER PRIMARY KEY)")
      self.update(f"INSERT INTO _grist_Tables (tableId) VALUES (?)", (tableId,))
      if len(action) == 2:
        return
      # Add any other columns from the dict in action[2]
      for [colId, colInfo] in action[2]:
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
      changed = tuple((self.colRef(tableId, colId), rowId, value) for colId, value in info.items())
      self.updateMany(f"INSERT OR IGNORE INTO `changes` (colRef, rowId, value) VALUES (?, ?, ?)", changed)
      return rowId
    return self.tran(invoke)


  def UpdateRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    info = action[3]
    keys = info.keys()
    cols_up = ', '.join(f'`{col}` = ?' for col in keys)
    values = list(convert(val) for val in info.values())
    cols = ', '.join(f'`{col}`' for col in info.keys())
    @measure
    def doUpdateRecord():
      prev = self.query(f"SELECT {cols} FROM `{tableId}` WHERE id = ?", (rowId,)).fetchone()
      if prev == tuple(values):
        return
      if not prev:
        raise Exception(f'No such row: {tableId}.{rowId}')
      self.update(f"UPDATE `{tableId}` SET {cols_up} WHERE id = ?", values + [rowId])
      changed = [(self.colRef(tableId, colId), rowId, values[index]) for index, colId in enumerate(keys) if prev[index] != values[index]]
      if changed:
        self.updateMany(f"INSERT OR IGNORE INTO `changes` (colRef, rowId, value) VALUES (?, ?, ?)", changed)
    self.tran(doUpdateRecord)

  
  @measure
  def DeleteRecord(self, action):
    tableId = action[1]
    rowId = action[2]
    def invoke():
      self.update(f"DELETE FROM `{tableId}` WHERE id = ?", (rowId,))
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
  '''
  Migrate a file to the new format. Mainly convert blobs to json arrays, and add all missing indexes.
  '''
  conn = sqlite3.connect(file)
  try:
    cursor = conn.cursor()

    try:
      # If this database is already migrated, we can skip
      cursor.execute("select * from recalc limit 1")
      cursor.close()
      return
    except sqlite3.OperationalError:
      pass

    cursor.execute("begin")

    # Read each column and encode all list to JSON arrays
    tables = cursor.execute("SELECT id, tableId FROM _grist_Tables").fetchall()
    for id, tableId in tables:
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